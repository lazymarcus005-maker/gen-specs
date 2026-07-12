---
description: Export a codegen-ready spec package to Git Issues (dry-run by default, per-service confirm before --live)
argument-hint: <story-id> [service] [--live]
---

Export the spec package of a story to Git Issues so a code generator agent can pick them up one at a time, per feature-work-git-issue.md. Issues are POINTERS (path + pinned commit SHA) — never copies of spec content.

Arguments: `$ARGUMENTS` — first token is the story id, optional second token is a single service id, optional `--live` flag.

Steps:

1. Resolve the story workspace: `story-<digits>-specs`. If missing, tell the user to run the pipeline first.
2. **Always start with the dry-run**, even when the user passed `--live`:
   ```
   python scripts/export_issues.py --story story-<digits>-specs [--service <service>]
   ```
   Show the full plan to the user: which services, how many issues (scaffold + per-API), titles, labels, blockedBy, actions (create/update/skip).
3. If the script reports a precondition failure, relay it verbatim and stop. Do not work around it — the fixes are the user's to make:
   - manifest not `codegen-ready` / service not `ready` → `/spec-run` or `/spec-status`
   - uncommitted spec changes → user commits first (never commit for them without asking)
   - tracker unreachable → `gh auth login` (or set `--repo`)
4. If the user did NOT pass `--live`: stop after showing the plan. Tell them to re-run with `--live` to execute.
5. If the user passed `--live`: creating issues is an external side effect — **confirm per service before firing**. For each non-skipped service in the plan, in `serviceGenerationOrder` order:
   a. Ask the user to confirm exporting THAT service (show its issue count).
   b. Only on an explicit yes, run:
      ```
      python scripts/export_issues.py --story story-<digits>-specs --service <service> --live
      ```
      (The script refuses `--live` without `--service` by design — never try to bypass that.)
   c. Report the created/updated issue numbers before moving to the next service.
6. The script records everything under `story-*-specs/.issues/` (state + append-only log). Never edit those files by hand, and never touch `.state/` — the two state stores are fully separate.
7. Re-running is safe: the script is idempotent via the `spec-issue-meta` marker (existing issues are updated or skipped, never duplicated).

Never call `gh issue create` / `gh issue edit` yourself in this command — all tracker access goes through the script so every action lands in the audit log.
