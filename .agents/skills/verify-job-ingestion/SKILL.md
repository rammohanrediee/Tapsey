---
name: verify-job-ingestion
description: Verify Tapsey's Python job feed parsing, shared catalogue scans, posting lifecycle, and user watch visibility.
---

# Verify job ingestion

Read `src/tal/features/jobs/{providers,service,entities}.py`, `tests/features/test_jobs.py`, and `wrangler.jsonc` or `cloudflare/worker.ts` when scheduling is involved. `FetchedFeed.complete` gates reconciliation, `scan_board` uses a board lease and 48-hour missing grace, and `scan_all_boards` processes a bounded due batch serially. Check those invariants against the current source rather than assuming they still hold.

- Use provider fixtures and an isolated database. Verify stable `(board_id, external_id)` upserts, unchanged IDs on repeat scans, edited descriptions, reopening, public catalogue visibility, and private watch visibility.
- Distinguish a verified complete empty feed from malformed rows, partial pagination, timeout, and failed fetch. Incomplete runs must leave existing postings live. If a grace policy is added, test its actual eligibility and timing.
- Test two workers contending for one board, expired lease recovery, retry timing, and transaction rollback. If parallel scans are introduced, verify they do not process one board twice.
- Run `python -m pytest tests/features/test_jobs.py tests/features/jobs/test_chat_search.py` and additional migration or PostgreSQL checks when the changed behavior requires them. Never run an ingestion test against production.

Report commands, passed and failed cases, and unverified risks.
