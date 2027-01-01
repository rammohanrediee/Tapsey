from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from tal.features.resumes.entities import Resume, ResumeTextBlock
from tal.features.resumes.errors import (
    ResumeExtractionError,
    ResumeNotFoundError,
    ResumeTextNotFoundError,
)
from tal.features.resumes.evidence_extraction import (
    EvidenceExtractor,
    extract_resume_evidence,
)
from tal.features.resumes.extraction import (
    ExtractedDocument,
    extract_docx,
    extract_pdf,
)
from tal.features.resumes.models import ResumeStatus
from tal.features.resumes.storage import StorageBackend
from tal.features.resumes.tal_cv import save_tal_cv

PDF_CONTENT_TYPE = "application/pdf"

DOCX_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)
RESUME_PROCESSING_STALE = timedelta(minutes=2)


def resume_processing_is_stale(updated_at: datetime, *, now: datetime | None = None) -> bool:
    moment = now or datetime.now(UTC)
    stamp = updated_at if updated_at.tzinfo is not None else updated_at.replace(tzinfo=UTC)
    return moment - stamp > RESUME_PROCESSING_STALE


async def save_extracted_document(
        *,
        resume_id:UUID,
        document:ExtractedDocument,
        session:AsyncSession
)->None:
    saved_blocks=[
        ResumeTextBlock(
            resume_id=resume_id,
            ordinal=ordinal,
            text=block.text,
            page_number=block.page_number,
            paragraph_number=block. paragraph_number,
        )
        for ordinal,block in enumerate(
            document.blocks,
            start=1
        )
    ]
    session.add_all(saved_blocks)
    await session.flush()

async def process_resume(
        *,
        resume_id:UUID,
        session:AsyncSession,
        storage:StorageBackend,
        evidence_extractor:EvidenceExtractor | None = None,
)->None:
    resume=await session.get(Resume,resume_id)

    if resume is None:
        raise ResumeNotFoundError()

    if resume.status==ResumeStatus.READY:
        if evidence_extractor is not None:
            await extract_resume_evidence(
                resume_id=resume.id, extractor=evidence_extractor, session=session
            )
            await session.commit()
        return

    if resume.status == ResumeStatus.PROCESSING and not resume_processing_is_stale(
        resume.updated_at
    ):
        return

    storage_key=resume.storage_key
    content_type=resume.content_type

    resume.status=ResumeStatus.PROCESSING
    await session.commit()
    try:
        data=await storage.download(
            storage_key=storage_key,
        )
        if content_type==PDF_CONTENT_TYPE:
            document=extract_pdf(data)
        elif content_type==DOCX_CONTENT_TYPE:
            document=extract_docx(data)
        else:
            raise ResumeExtractionError()

        await save_extracted_document(
            resume_id=resume.id,
            document=document,
            session=session,
        )
        resume.status=ResumeStatus.READY
        await save_tal_cv(session, resume.user_id, resume.id)
        await session.commit()
    except (ResumeExtractionError, ResumeTextNotFoundError):
        await session.rollback()
        failed = await session.get(Resume, resume_id)
        if failed is not None:
            failed.status = ResumeStatus.FAILED
            await session.commit()
        raise
    except Exception:
        await session.rollback()
        failed = await session.get(Resume, resume_id)
        if failed is not None:
            failed.status = ResumeStatus.FAILED
            await session.commit()
        raise
    if evidence_extractor is not None:
        await extract_resume_evidence(
            resume_id=resume.id,
            extractor=evidence_extractor,
            session=session,
        )
        await session.commit()
