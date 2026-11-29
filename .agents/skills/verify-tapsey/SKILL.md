---
name: verify-tapsey
description: Validate a Tapsey change with the project's real Python, database, frontend, and Cloudflare checks as applicable.
---

# Verify Tapsey

Read `AGENTS.md`, `Makefile`, `pyproject.toml`, `frontend/package.json`, and the changed code before choosing checks. Python commands are `python -m pytest`, `ruff check .`, and `mypy`; `Makefile` wraps them. Frontend and Worker checks use their actual npm/TypeScript commands. Do not imply a check passed because it is configured.

- Run focused tests first, then broaden to the affected package or full suite when a real integration risk remains. For API behavior, use `TestClient` and existing dependency overrides; for migration changes, use isolated PostgreSQL and Alembic rather than only SQLite model creation.
- For catalogue changes, verify ingestion through `jobs/service.py`, retrieval through `/api/v1/jobs`, matching through `chat_search_jobs`, and user isolation. For résumé/evaluation changes, verify evidence review, `TalCV`, report, optimization, approval, and PDF ownership as applicable.
- If a live local stack is needed, use synthetic users and fixtures, confirm the target database is local/isolated before writes, and stop only resources started for this check. Do not deploy or migrate production as part of verification.
- For visible user journeys, follow `verify-tapsey-browser` as well. API tests alone do not establish that the browser flow works.

Report exact commands and outcomes, including skipped or unavailable checks.
