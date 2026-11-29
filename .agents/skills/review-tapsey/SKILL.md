---
name: review-tapsey
description: Review Tapsey changes for correctness, security, data integrity, and regressions without editing code unless requested.
---

# Review Tapsey

Read `AGENTS.md`, inspect `git status`, and establish the requested diff scope. Preserve unrelated uncommitted changes. Review the changed call paths and relevant tests, including migrations and Cloudflare code when affected.

Prioritize concrete failures: incomplete ATS feeds closing live jobs in `jobs/service.py`, duplicate or concurrent board scans, unsafe external URLs, user-owned data crossing account boundaries, stale résumé evidence in CV approval, tracker/evaluation consistency, and scheduled scan timeouts. Cite file and line evidence and explain the triggering condition. Distinguish implemented safeguards from proposals.

Run targeted checks if they help confirm a finding. A review alone does not authorize edits, pushes, deployments, or sending source code to an external review service. Report actionable findings by severity, followed by test gaps and limits of the review.
