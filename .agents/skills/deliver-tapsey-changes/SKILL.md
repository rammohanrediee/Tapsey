---
name: deliver-tapsey-changes
description: Prepare Tapsey branch names, commit history, and GitHub delivery with plain project language and explicit user authorization.
---

# Deliver Tapsey changes

Read `AGENTS.md`, then inspect `git status`, the relevant diff, recent commit subjects, the current branch, its upstream, and the remote before proposing or changing Git history. Use any installed Git workflow skill in addition to this project rule.

- Stay on the current branch. Create a branch only when the user asked for one, the current branch is the protected default and the change should not land there, or this work does not belong with the commits already on the branch. Name that branch for the work itself in ordinary project language. Do not use a coding tool, model, agent, or session name as a branch prefix or suffix. If the current local branch has such a name, rename it before proposing a push. If a branch is already published, explain the remote impact before changing it; never force-push by default.
- Write commit subjects that describe a verified outcome in the style of nearby human-written history. Keep bodies specific to the actual diff. Do not add generated-work notices, model co-author trailers, self-referential process notes, or canned claims about quality or testing. Do not invent a test result.
- Before any proposed push, inspect every outgoing commit's full message and trailers, not only its subject. If an existing outgoing commit carries tool branding or a model co-author trailer, flag the exact commit and stop delivery until its history is resolved. Rewrite only unpublished commits when the user has authorized that history change; never silently rewrite shared history.
- Keep tool branding and generated-work signatures out of product-facing names, comments, copy, documentation, and examples. Preserve a tool or provider name when it is a real integration or a necessary instruction for development. Review the final diff for accidental scaffolding and unrelated files.
- Scope each commit to its intended change. Do not stage secrets, scratch directories, or unrelated work. Run checks that fit the diff and report their results. When asked only to show or review commits, do not commit or push. Commit or push only when the user's current request explicitly authorizes that action; a commit request alone does not authorize a push.

Before delivery, report the branch and remote destination, the commits included, checks run, and any uncommitted files left behind. If Git metadata is write-protected, report the exact failed operation and keep the change local; do not work around the restriction by editing `.git` files directly.
