---
description: Sync exported Git Issues after the spec package changed (dry-run by default)
argument-hint: <story-id> [--live]
---

After a spec change (new decision → `/spec-answer` → `/spec-run` regenerate → commit), bring the exported Git Issues back in line with the spec package, per feature-work-git-issue.md section 5.

Arguments: `$ARGUMENTS` — first token is the story id, optional `--live` flag.

Steps:

1. Resolve the story workspace: `story-<digits>-specs`. If `<story>/.issues/issues-state.json` doesn't exist, tell the user nothing was exported yet (`/spec-export-issues` first) and stop.
2. **Always start with the dry-run**, even when the user passed `--live`. Note: sync's dry-run does READ issue state from the tracker (to classify open/closed/diverged/in-progress) so `gh` auth is required even here — but it mutates nothing:
   ```
   python scripts/sync_issues.py --story story-<digits>-specs
   ```
   Show the user exactly what would happen per issue:
   - open + untouched → body re-pinned to new SHA + comment listing changed files
   - open with work in progress (comments / diverged body) → comment + label `spec-updated` only, body untouched
   - closed → new `type:rework` issue referencing the original
   - unchanged issues are never touched (the script guarantees no mass-update)
3. If it reports a precondition failure (uncommitted changes, tracker unreachable), relay it verbatim and stop.
4. If the user did NOT pass `--live`: stop after the plan. Commenting/updating issues is an external side effect.
5. If the user passed `--live`: confirm once with the user (show the plan summary), then run:
   ```
   python scripts/sync_issues.py --story story-<digits>-specs --live
   ```
   Report the results, including any issue reported as DIVERGED (edited on the tracker) — those need the user's manual reconciliation; the script deliberately never overwrites them.
6. Issues labeled `spec-gap` by a coding agent flow back into the original pipeline: point the user at `/spec-answer` for the question raised in the issue comments — this command never answers questions or edits specs itself.

Never comment/edit issues via `gh` directly in this command — all tracker access goes through the script so every action lands in `.issues/issues.log.jsonl`. Never touch `.state/`.
