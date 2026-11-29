---
name: add-job-provider
description: Add or change a public ATS feed adapter in Tapsey's Python job collector.
---

# Add a job provider

Read `AGENTS.md`, then inspect `src/tal/features/jobs/providers.py`, `service.py`, `entities.py`, and `tests/features/test_jobs.py` before changing a provider. Tapsey currently recognizes Greenhouse, Lever, Lever EU, Ashby, and Workable. `parse_board_url`, `feed_url`, `normalize_jobs`, and `fetch_jobs` form the current adapter contract; there is no provider registry or shared HTTP client yet.

- Verify the provider's current public endpoint, URL/board identifier rules, pagination, and permitted access before implementation. Accept only validated HTTPS provider URLs; keep network requests bounded and avoid following redirects to arbitrary hosts.
- Map postings to `FoundJob` with stable provider IDs and source URLs. Preserve unknown fields as unknown. A feed that is malformed, truncated, or missing pages must fail or be marked incomplete; it must never look like an authoritative empty feed to `scan_board`.
- Keep persistence in `src/tal/features/jobs/service.py`. For paginated adapters, set `FetchedFeed.complete=False` on any partial result so reconciliation cannot close jobs. Introduce a registry or common client only when multiple adapters actually need it.
- Add fixture tests for valid, empty, malformed, and paginated responses where applicable. Cover a partial fetch that must not close existing jobs. Run `python -m pytest tests/features/test_jobs.py` and `ruff check` on changed Python files.

Report the provider's supported board URL shape, completeness rule, verification performed, and remaining limits.
