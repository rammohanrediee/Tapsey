---
name: database-migration
description: Change Tapsey's SQLAlchemy schema and Alembic migrations while preserving existing data and ownership.
---

# Database migration

Read `AGENTS.md`, the affected `src/tal/features/*/entities.py` models, `src/tal/db/base.py`, `migrations/env.py`, and the latest revision in `migrations/versions/`. Tapsey's PostgreSQL schema is managed by Alembic; tests often create SQLAlchemy tables on SQLite, which does not validate PostgreSQL migration behavior.

- Keep models and migrations aligned. Plan existing-row backfills, nullability, indexes, uniqueness, foreign keys, and deployment order before adding constraints. Preserve IDs and user ownership; do not rewrite an applied revision.
- For job changes, retain `(provider, slug)` board identity, `(board_id, external_id)` posting identity, and user-scoped watches unless the task explicitly changes those contracts. For private data, inspect the actual ownership path through `User` and related records.
- Verify upgrade against an isolated PostgreSQL database when one is available, especially for PostgreSQL-specific SQL or populated-data changes. Use the targeted unit tests for model and service behavior. State clearly if migration execution was unavailable; SQLite `create_all` is not a substitute.
- Do not run migrations against production or use production credentials without explicit authorization.

Report the revision, data effect, verification result, and recovery path for nontrivial changes.
