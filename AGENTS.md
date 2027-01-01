# Tapsey Agent Guidance

## Agent skills

Project skills use the portable `SKILL.md` format in `.agents/skills/`. If your agent
does not discover them automatically, read the matching file before that task:

| Task | Skill |
| --- | --- |
| Add or change an ATS adapter | `.agents/skills/add-job-provider/SKILL.md` |
| Change SQLAlchemy models or Alembic | `.agents/skills/database-migration/SKILL.md` |
| Discover or validate company boards | `.agents/skills/discover-company-boards/SKILL.md` |
| Prepare branches, commits, or GitHub delivery | `.agents/skills/deliver-tapsey-changes/SKILL.md` |
| Change candidate, report, CV, or tracker flows | `.agents/skills/implement-career-workflow/SKILL.md` |
| Review code without implementing | `.agents/skills/review-tapsey/SKILL.md` |
| Verify the job collector or lifecycle | `.agents/skills/verify-job-ingestion/SKILL.md` |
| Verify an implemented feature | `.agents/skills/verify-tapsey/SKILL.md` |
| Verify a user journey in a real browser | `.agents/skills/verify-tapsey-browser/SKILL.md` |
| Change FastAPI routes, models, or dependencies | `.agents/skills/fastapi/SKILL.md` |

Use a skill only for the task it describes and check the current source before following it.

For a focused security review or a full audit, use the installed `security-audit`
skill when available. It is an optional deep-dive workflow, not a project skill
required for ordinary changes; agents without it can still follow the project
skills above.

### Git and GitHub

Use `deliver-tapsey-changes` before naming a branch, preparing commit messages,
committing, or pushing. Create a branch only when the current branch is the wrong
place for the change. Keep tool and agent branding out of branch names, commit
subjects and bodies, pull requests, and product-facing code or documentation.
Write that GitHub text in plain project language. Never add a generated-work
signature or model co-author trailer. Preserve factual names when they are
required to describe a real integration. Read the global
`professional-git-commits` skill as well when it is installed.

Shared catalogue collection runs independently of individual searches. Keep résumé
evidence, CVs, evaluations, career memories, and applications scoped to their owner.
Tapsey uses its FastAPI modules and PostgreSQL as the source of truth; add new services
only when the existing modules cannot support the work.

### Issue tracker
Tapsey tracks planning and implementation work in GitHub Issues. See `docs/agents/issue-tracker.md`.

### Triage labels
Use the five default triage labels. See `docs/agents/triage-labels.md`.

### Domain docs
Use a single root `CONTEXT.md` and root `docs/adr/` when those documents are created. See `docs/agents/domain.md`.
