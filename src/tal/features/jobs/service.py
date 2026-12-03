"""Shared ingestion and user-scoped discovery for public job boards."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tal.features.jobs.entities import JobBoard, JobPosting, JobScan, JobWatch
from tal.features.jobs.providers import BoardSource, fetch_jobs, parse_board_url
from tal.features.jobs.schemas import JobSearchFilters

SCAN_COOLDOWN = timedelta(minutes=5)
SCAN_LEASE = timedelta(minutes=3)
MISSING_GRACE = timedelta(hours=48)
CATALOG_SCAN_INTERVAL = timedelta(hours=6)
FAILED_SCAN_INTERVAL = timedelta(hours=1)
MAX_BOARDS_PER_TICK = 5
CATALOG_BOARDS = (
    ("https://job-boards.greenhouse.io/twilio", "Twilio"),
    ("https://job-boards.greenhouse.io/freshprints", "Fresh Prints"),
    ("https://job-boards.greenhouse.io/kalshi", "Kalshi"),
    ("https://job-boards.greenhouse.io/alphasenseindia", "AlphaSense India"),
    ("https://job-boards.greenhouse.io/udacity", "Udacity"),
    ("https://job-boards.greenhouse.io/discord", "Discord"),
    ("https://jobs.lever.co/Sprinto", "Sprinto"),
    ("https://jobs.lever.co/neuron7", "Neuron7"),
    ("https://jobs.ashbyhq.com/secfix", "Secfix"),
    ("https://jobs.ashbyhq.com/firstwork", "FirstWork"),
    ("https://jobs.ashbyhq.com/linear", "Linear"),
    ("https://apply.workable.com/permutable", "Permutable"),
    ("https://apply.workable.com/digitals", "Digitals AI"),
    ("https://jobs.smartrecruiters.com/SmartRecruiters", "SmartRecruiters"),
    ("https://jobs.recruitee.com", "Tellent"),
    ("https://foundationai.applytojob.com/apply", "Foundation AI"),
    ("https://jobs.jobvite.com/xperi", "Xperi"),
)


async def ensure_catalog(session: AsyncSession) -> None:
    for url, company_name in CATALOG_BOARDS:
        source = parse_board_url(url)
        board = await session.scalar(
            select(JobBoard).where(
                JobBoard.provider == source.provider, JobBoard.slug == source.slug
            )
        )
        if board is None:
            board = JobBoard(
                provider=source.provider,
                slug=source.slug,
                board_url=source.board_url,
                company_name=company_name,
                is_catalog=True,
            )
            session.add(board)
        else:
            if not board.is_catalog:
                board.company_name = company_name
            board.is_catalog = True
    await session.commit()


async def register_catalog_board(
    session: AsyncSession, board_url: str, company_name: str
) -> JobBoard:
    """Promote one curated public board after a complete provider probe."""
    name = company_name.strip()
    if not name or len(name) > 200:
        raise ValueError("Company name must be 1-200 characters")
    source = parse_board_url(board_url)
    board = await session.scalar(
        select(JobBoard).where(JobBoard.provider == source.provider, JobBoard.slug == source.slug)
    )
    if board is not None and board.is_catalog:
        if board.company_name != name:
            board.company_name = name
            await session.commit()
        return board
    feed = await fetch_jobs(source)
    if not feed.complete:
        raise ValueError("Incomplete board probe")
    if board is None:
        board = JobBoard(
            provider=source.provider,
            slug=source.slug,
            board_url=source.board_url,
            company_name=name,
            is_catalog=True,
        )
        session.add(board)
    else:
        board.company_name = name
        board.board_url = source.board_url
        board.is_catalog = True
        board.last_scanned_at = None
        board.last_error = None
    await session.commit()
    return board


async def list_catalog(session: AsyncSession) -> list[JobBoard]:
    result = await session.execute(
        select(JobBoard).where(JobBoard.is_catalog.is_(True)).order_by(JobBoard.company_name)
    )
    return list(result.scalars().all())


async def watch_board(session: AsyncSession, user_id: UUID, board_url: str) -> JobBoard:
    source = parse_board_url(board_url)
    result = await session.execute(
        select(JobBoard).where(JobBoard.provider == source.provider, JobBoard.slug == source.slug)
    )
    board = result.scalar_one_or_none()
    if board is None:
        board = JobBoard(
            provider=source.provider,
            slug=source.slug,
            board_url=source.board_url,
            company_name=source.slug.replace("-", " ").title(),
        )
        session.add(board)
        await session.flush()
    watched = await session.scalar(
        select(JobWatch.id).where(JobWatch.user_id == user_id, JobWatch.board_id == board.id)
    )
    if watched is None:
        session.add(JobWatch(user_id=user_id, board_id=board.id))
    await session.commit()
    return board


async def list_watches(session: AsyncSession, user_id: UUID) -> list[JobBoard]:
    result = await session.execute(
        select(JobBoard)
        .join(JobWatch, JobWatch.board_id == JobBoard.id)
        .where(JobWatch.user_id == user_id)
        .order_by(JobBoard.company_name)
    )
    return list(result.scalars().all())


async def unwatch_board(session: AsyncSession, user_id: UUID, board_id: UUID) -> bool:
    watch = await session.scalar(
        select(JobWatch).where(JobWatch.user_id == user_id, JobWatch.board_id == board_id)
    )
    if watch is None:
        return False
    await session.delete(watch)
    await session.commit()
    return True


async def scan_board(session: AsyncSession, board: JobBoard, *, force: bool = False) -> JobScan:
    now = datetime.now(UTC)
    token = uuid4()
    claim = update(JobBoard).where(
        JobBoard.id == board.id,
        or_(JobBoard.scan_lease_until.is_(None), JobBoard.scan_lease_until <= now),
    )
    if not force:
        claim = claim.where(
            or_(JobBoard.last_scanned_at.is_(None), JobBoard.last_scanned_at <= now - SCAN_COOLDOWN)
        )
    claimed = await session.scalar(
        claim.values(scan_lease_token=token, scan_lease_until=now + SCAN_LEASE).returning(
            JobBoard.id
        )
    )
    await session.commit()
    if claimed is None:
        return JobScan(board_id=board.id, status="skipped", found_count=0)
    await session.execute(
        update(JobScan)
        .where(
            JobScan.board_id == board.id,
            JobScan.status == "running",
            JobScan.created_at <= now - SCAN_LEASE,
        )
        .values(status="failed", error="Scan lease expired")
    )
    scan = JobScan(board_id=board.id, status="running")
    session.add(scan)
    await session.commit()
    try:
        feed = await fetch_jobs(BoardSource(board.provider, board.slug, board.board_url))
        if not feed.complete:
            raise ValueError("Incomplete job feed")
        finished = datetime.now(UTC)
        locked_board = await session.scalar(
            select(JobBoard)
            .where(JobBoard.id == board.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if locked_board is None or locked_board.scan_lease_token != token:
            scan.status = "superseded"
            await session.commit()
            return scan
        scan.source_snapshot = feed.source_snapshot
        existing = {
            posting.external_id: posting
            for posting in (
                await session.scalars(select(JobPosting).where(JobPosting.board_id == board.id))
            ).all()
        }
        seen: set[str] = set()
        for found in feed.jobs:
            if found.external_id in seen:
                raise ValueError("Duplicate job ID in feed")
            seen.add(found.external_id)
            posting = existing.get(found.external_id)
            if posting is None:
                posting = JobPosting(
                    board_id=board.id,
                    external_id=found.external_id,
                    title=found.title,
                    job_url=found.job_url,
                    apply_url=found.apply_url,
                )
                session.add(posting)
            posting.title = found.title
            posting.location = found.location
            posting.work_mode = found.work_mode
            posting.employment_type = found.employment_type
            posting.posted_at = found.posted_at
            posting.hiring_countries = (
                "|" + "|".join(found.hiring_countries) + "|" if found.hiring_countries else None
            )
            posting.hiring_regions = (
                "|" + "|".join(found.hiring_regions) + "|" if found.hiring_regions else None
            )
            posting.hiring_worldwide = found.hiring_worldwide
            posting.workplace_city = found.workplace_city
            posting.workplace_country = found.workplace_country
            posting.role_category = found.role_category
            posting.seniority = found.seniority
            posting.contract_type = found.contract_type
            posting.salary_min = found.salary_min
            posting.salary_max = found.salary_max
            posting.salary_currency = found.salary_currency
            posting.salary_period = found.salary_period
            posting.visa_sponsorship = found.visa_sponsorship
            posting.relocation = found.relocation
            posting.english_level = found.english_level
            posting.experience_min_years = found.experience_min_years
            posting.description = found.description
            posting.job_url = found.job_url
            posting.apply_url = found.apply_url
            posting.is_live = True
            posting.last_seen_at = finished
            posting.last_verified_at = finished
        for posting in existing.values():
            last_seen = posting.last_seen_at
            if last_seen.tzinfo is None:
                last_seen = last_seen.replace(tzinfo=UTC)
            if (
                posting.external_id not in seen
                and posting.is_live
                and last_seen <= finished - MISSING_GRACE
            ):
                posting.is_live = False
                posting.last_verified_at = finished
        locked_board.last_error = None
        locked_board.last_scanned_at = finished
        locked_board.scan_lease_token = None
        locked_board.scan_lease_until = None
        scan.status = "success"
        scan.found_count = len(seen)
    except Exception as error:
        await session.rollback()
        restored_board = await session.get(JobBoard, board.id)
        restored_scan = await session.get(JobScan, scan.id)
        assert restored_board is not None and restored_scan is not None
        scan = restored_scan
        if restored_board.scan_lease_token == token:
            restored_board.last_error = str(error)[:300]
            restored_board.last_scanned_at = datetime.now(UTC)
            restored_board.scan_lease_token = None
            restored_board.scan_lease_until = None
        scan.status = "failed"
        scan.error = str(error)[:300]
    await session.commit()
    return scan


async def scan_watches(session: AsyncSession, user_id: UUID) -> list[JobScan]:
    boards = await list_watches(session, user_id)
    return [await scan_board(session, board) for board in boards]


async def scan_all_boards(session: AsyncSession) -> list[JobScan]:
    await ensure_catalog(session)
    now = datetime.now(UTC)
    boards = list(
        (
            await session.execute(
                select(JobBoard)
                .where(
                    or_(
                        JobBoard.is_catalog.is_(True),
                        JobBoard.id.in_(select(JobWatch.board_id)),
                    ),
                    or_(
                        JobBoard.last_scanned_at.is_(None),
                        and_(
                            JobBoard.last_error.is_not(None),
                            JobBoard.last_scanned_at <= now - FAILED_SCAN_INTERVAL,
                        ),
                        and_(
                            JobBoard.last_error.is_(None),
                            JobBoard.last_scanned_at <= now - CATALOG_SCAN_INTERVAL,
                        ),
                    ),
                    or_(JobBoard.scan_lease_until.is_(None), JobBoard.scan_lease_until <= now),
                )
                .order_by(JobBoard.last_scanned_at.asc().nullsfirst(), JobBoard.created_at)
                .limit(MAX_BOARDS_PER_TICK)
            )
        ).scalars()
    )
    return [await scan_board(session, board, force=True) for board in boards]


async def list_jobs(
    session: AsyncSession,
    user_id: UUID,
    *,
    query: str | None = None,
    location: str | None = None,
    work_mode: str | None = None,
    company: str | None = None,
    since_days: int | None = None,
    live_only: bool = True,
    offset: int = 0,
    include_description_in_query: bool = False,
    limit: int = 51,
    search: JobSearchFilters | None = None,
) -> list[tuple[JobPosting, JobBoard]]:
    statement = (
        select(JobPosting, JobBoard)
        .join(JobBoard, JobPosting.board_id == JobBoard.id)
        .outerjoin(JobWatch, and_(JobWatch.board_id == JobBoard.id, JobWatch.user_id == user_id))
        .where(or_(JobBoard.is_catalog.is_(True), JobWatch.id.is_not(None)))
    )
    if live_only:
        statement = statement.where(JobPosting.is_live.is_(True))
    if query:
        query_clause = [
            JobPosting.title.ilike(f"%{query}%"),
            JobBoard.company_name.ilike(f"%{query}%"),
        ]
        if include_description_in_query:
            query_clause.append(JobPosting.description.ilike(f"%{query}%"))
        statement = statement.where(or_(*query_clause))
    if location:
        statement = statement.where(JobPosting.location.ilike(f"%{location}%"))
    if work_mode:
        statement = statement.where(JobPosting.work_mode.ilike(f"%{work_mode}%"))
    if company:
        statement = statement.where(JobBoard.company_name.ilike(f"%{company}%"))
    if since_days:
        statement = statement.where(
            JobPosting.first_seen_at >= datetime.now(UTC) - timedelta(days=since_days)
        )
    if search is not None:
        if search.query:
            statement = statement.where(
                or_(
                    JobPosting.title.icontains(search.query, autoescape=True),
                    JobBoard.company_name.icontains(search.query, autoescape=True),
                    JobPosting.description.icontains(search.query, autoescape=True),
                )
            )
        for terms, column, negate in (
            (search.title_terms, JobPosting.title, False),
            (search.exclude_title_terms, JobPosting.title, True),
            (search.description_terms, JobPosting.description, False),
            (search.exclude_description_terms, JobPosting.description, True),
            (search.location_exclude_terms, JobPosting.location, True),
        ):
            if terms:
                clause = or_(*(column.icontains(term, autoescape=True) for term in terms))
                statement = statement.where(or_(column.is_(None), ~clause) if negate else clause)
        for values, column in (
            (search.role_categories, JobPosting.role_category),
            (search.seniorities, JobPosting.seniority),
            (search.work_modes, JobPosting.work_mode),
            (search.employment_types, JobPosting.employment_type),
            (search.contract_types, JobPosting.contract_type),
            (search.companies, JobBoard.company_name),
            (search.sources, JobBoard.provider),
            (search.relocation, JobPosting.relocation),
            (search.english_levels, JobPosting.english_level),
        ):
            if values:
                statement = statement.where(
                    func.lower(column).in_([value.lower() for value in values])
                )
        if search.exclude_companies:
            statement = statement.where(
                ~func.lower(JobBoard.company_name).in_(
                    [value.lower() for value in search.exclude_companies]
                )
            )
        if search.countries:
            statement = statement.where(
                or_(
                    JobPosting.hiring_worldwide.is_(True),
                    *(
                        JobPosting.hiring_countries.contains(f"|{code.upper()}|")
                        for code in search.countries
                    ),
                )
            )
        if search.regions:
            statement = statement.where(
                or_(*(JobPosting.hiring_regions.contains(f"|{value}|") for value in search.regions))
            )
        if search.cities:
            statement = statement.where(
                or_(
                    *(
                        JobPosting.workplace_city.icontains(city, autoescape=True)
                        for city in search.cities
                    )
                )
            )
        if search.locations:
            statement = statement.where(
                or_(
                    *(
                        JobPosting.location.icontains(place, autoescape=True)
                        for place in search.locations
                    )
                )
            )
        if search.skills:
            matches = [
                or_(
                    JobPosting.title.icontains(skill, autoescape=True),
                    JobPosting.description.icontains(skill, autoescape=True),
                )
                for skill in search.skills
            ]
            statement = statement.where(
                and_(*matches) if search.require_all_skills else or_(*matches)
            )
        for skill in search.exclude_skills:
            statement = statement.where(
                ~JobPosting.title.icontains(skill, autoescape=True),
                or_(
                    JobPosting.description.is_(None),
                    ~JobPosting.description.icontains(skill, autoescape=True),
                ),
            )
        if search.experience_max_years is not None:
            statement = statement.where(
                JobPosting.experience_min_years <= search.experience_max_years
            )
        if search.visa_sponsorship is not None:
            statement = statement.where(JobPosting.visa_sponsorship.is_(search.visa_sponsorship))
        if search.salary_currency:
            statement = statement.where(
                JobPosting.salary_currency == search.salary_currency.upper()
            )
        if search.salary_period:
            statement = statement.where(JobPosting.salary_period == search.salary_period)
        if search.salary_min is not None:
            statement = statement.where(
                func.coalesce(JobPosting.salary_max, JobPosting.salary_min) >= search.salary_min
            )
        if search.salary_max is not None:
            statement = statement.where(JobPosting.salary_min <= search.salary_max)
        if search.posted_within_days:
            statement = statement.where(
                JobPosting.posted_at
                >= datetime.now(UTC) - timedelta(days=search.posted_within_days)
            )
        if search.new_within_days:
            statement = statement.where(
                JobPosting.first_seen_at
                >= datetime.now(UTC) - timedelta(days=search.new_within_days)
            )
    result = await session.execute(
        statement.order_by(JobPosting.last_seen_at.desc(), JobPosting.id)
        .offset(offset)
        .limit(limit)
    )
    return list(result.all())


async def job_facets(session: AsyncSession, user_id: UUID) -> dict[str, list[str]]:
    """Return only values present in public catalogue or this user's watched jobs."""
    columns = {
        "companies": JobBoard.company_name,
        "sources": JobBoard.provider,
        "role_categories": JobPosting.role_category,
        "seniorities": JobPosting.seniority,
        "work_modes": JobPosting.work_mode,
        "employment_types": JobPosting.employment_type,
        "contract_types": JobPosting.contract_type,
        "workplace_cities": JobPosting.workplace_city,
        "relocation": JobPosting.relocation,
        "english_levels": JobPosting.english_level,
        "salary_currencies": JobPosting.salary_currency,
        "salary_periods": JobPosting.salary_period,
        "countries": JobPosting.hiring_countries,
        "regions": JobPosting.hiring_regions,
    }
    result: dict[str, list[str]] = {}
    for name, column in columns.items():
        values = (
            await session.scalars(
                select(column)
                .distinct()
                .select_from(JobPosting)
                .join(JobBoard, JobPosting.board_id == JobBoard.id)
                .outerjoin(
                    JobWatch,
                    and_(JobWatch.board_id == JobBoard.id, JobWatch.user_id == user_id),
                )
                .where(
                    JobPosting.is_live.is_(True),
                    or_(JobBoard.is_catalog.is_(True), JobWatch.id.is_not(None)),
                    column.is_not(None),
                )
            )
        ).all()
        if name in {"countries", "regions"}:
            result[name] = sorted(
                {part for value in values if value for part in value.strip("|").split("|") if part}
            )
        else:
            result[name] = sorted({value for value in values if value})
    return result
