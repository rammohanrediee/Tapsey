---
name: verify-tapsey-browser
description: Prove a changed Tapsey user journey in a real browser, including shared jobs and private career data when relevant.
---

# Verify Tapsey in a browser

Use this after a UI or end-to-end workflow change, or when asked to prove that a Tapsey journey works. Read `AGENTS.md`, `README.md` local setup, the changed frontend component, and its backend route. Use Playwright or an equivalent real-browser tool available in the agent's harness. This skill is complementary to `verify-tapsey`; do not replace API, migration, or unit checks with screenshots.

- Start the local frontend and backend against an isolated database with synthetic accounts and data. Confirm the browser's frontend `/backend` proxy reaches that backend. Use synthetic PDF/DOCX résumé and job descriptions; do not use personal résumés, production accounts, production data, live provider scans, or deployment for this check.
- Navigate and interact through the visible UI, taking a fresh DOM snapshot after navigation or major state changes. Assert the rendered result and inspect failed network requests or console errors. Capture a screenshot or trace only when it helps explain a failure; keep artifacts out of version control.
- For shared catalogue changes: sign in as user A, open `/jobs`, verify **Public sources** and **Open roles**, apply a role or company filter, and reload to confirm the result comes from the API. Sign in as user B and confirm the same catalogue is visible. If testing watches, verify A's **Watch another board** entry is absent from B's watched boards; use a local feed fixture, not a live ATS.
- For career changes: in `/proofs`, upload a synthetic résumé and review at least one extracted claim. In `/evaluations`, confirm the saved Tapsey CV, add a synthetic job, inspect its report card, request **Optimize my Tapsey CV for this job**, inspect the tailored draft, approve it, and confirm the PDF download. In `/applications`, verify the resulting item only if that workflow created one. Reload at meaningful save points to prove persistence.
- Check ownership with user B whenever private data is in scope: A's résumé, evidence, report, tailored CV, PDF, and applications must not appear in B's UI. For API ownership errors that the UI cannot expose, use `verify-tapsey` with two-user API tests.

Choose only the journeys affected by the change unless a full browser smoke test was requested. If local auth, résumé processing, AI evaluation, or browser tooling is unavailable, stop that step and report the exact blocker; do not mark it passed. Report the URL/environment, synthetic fixture, browser tool, steps performed, observed results, and any skipped checks.
