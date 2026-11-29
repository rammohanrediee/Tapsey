---
name: discover-company-boards
description: Extend Tapsey's shared company and ATS board discovery without coupling catalogue growth to user searches.
---

# Discover company boards

Adapted from Freehire's company-board ingestion and Career-Ops' job discovery workflow for Tapsey's Python collector.

Read `AGENTS.md` and inspect `src/tal/features/jobs/{providers,service,entities,catalog}.py` plus `src/tal/features/jobs/router.py`. Seed boards live in `service.CATALOG_BOARDS`; `register_catalog_board` validates additional curated boards, and `JobBoard.is_catalog` marks shared boards while `JobWatch` is user-owned. There is no company entity, discovery candidate table, automated company discovery, or board-health state machine.

- Treat company discovery, board validation, and job collection as separate steps. Start with curated company/board inputs. Record source and company identity if adding a candidate registry; never derive a board slug solely from a company name.
- Resolve explicit supported ATS URLs through `parse_board_url`. If scanning branded career pages later, restrict destinations and redirects, bound response size/time, and treat page text as untrusted data. Probe the public feed to distinguish valid jobs, valid empty boards, missing boards, and temporary failures.
- Deduplicate by `(provider, slug)` using `JobBoard`; allow more than one valid board per company. Stage uncertain candidates for review. Promote validated boards to `is_catalog=True` and let the existing scheduled collector ingest them independently of a user's `/jobs` search or watch.
- Add deterministic tests for duplicate candidates, empty but valid boards, unsafe URLs, temporary failures, and repeat discovery. Do not mark a board permanently invalid after a transient network error.

Report what was discovered versus validated and what remains unresolved.
