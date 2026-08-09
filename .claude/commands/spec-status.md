---
description: Show pipeline state, open questions, and codegen readiness for a story
argument-hint: [story-id]
---

Report the current state of a story workspace. Read-only -- this command never writes anything.

Story id: `$ARGUMENTS` (optional). If omitted, look for a single `story-*-specs/` directory in the repo root; if there are zero or more than one, ask the user which story to check.

Steps:

1. Resolve the story workspace path: `story-<digits>-specs`. If it doesn't exist, tell the user to run `/spec-init <story-id>` first.
2. Run `python scripts/state.py --story <dir> show` and summarize: current stage, overall status (`in-progress` / `waiting-for-user` / `blocked` / `completed`), and per-stage pass/fail/attempt counts.
3. Read `<dir>/questions.yml`. List every `status: open` question grouped by priority (`blocking` first), with its id, question text, and recommended option if any.
4. If `<dir>/.state/state.json` has non-empty `invalidatedArtifacts`, list them -- these are stale and will be regenerated on the next `/spec-run`.
5. If `<dir>/manifest.yml` exists, read it and report: overall `status`, each service's `status`, gateway status if `gateway.affected` is true, and how many APIs are `ready` vs `blocked`.
6. If `<dir>/validation-report.yml` exists, read it and report which specific gates are failing per blocked service (not just "blocked" -- the actual gate names and `items`), so the user knows exactly what to fix.
7. If `<dir>/.issues/issues-state.json` exists, read it and report the issue export status (this is the Git Issue Export feature's own state — separate from `.state/`):
   - Per service: export status (`not-exported` / `exported` / `out-of-sync` / `closed`), scaffold issue number, and per-API issue numbers with their `state` (open/closed) and pinned `specSha`.
   - Compare each pinned `specSha` against current `git rev-parse HEAD`: if they differ, note the service may be out of sync and suggest `/spec-sync-issues <story-id>`.
   - Count open `spec-gap` issues if the tracker is reachable (`gh issue list --repo <repo> --label spec-gap --label spec-gen --state open`); if it isn't reachable, say so instead of guessing. These are questions from coding agents waiting to flow back through `/spec-answer`.
8. If `<dir>/requirements.yml` exists and `<dir>/.cache/` contains `SRC-*.txt` files, run `python scripts/check_no_invent.py --story <dir>` and report the result. This flags requirements whose statement has low token-overlap with the sources (catches mid-tier LLMs inventing requirements instead of creating questions). If it flags anything, tell the user those requirements should be reviewed — they may need to become open questions via the gap-analyzer instead.
9. End with one clear line telling the user what to do next:
   - Open blocking questions exist -> `/spec-answer <story-id> <q-id> <answer>`
   - No blocking questions but stages remain -> `/spec-run <story-id>`
   - `manifest.yml` status is `codegen-ready` and no `.issues/` yet -> tell them the spec package is ready; point at `manifest.yml` as the entry point, mention `/spec-export-issues <story-id>` to turn it into Git Issues, and `/spec-codegen-test <story-id> <apiId>` to run the codegen acceptance test (DoD #12).
   - Issues exported but pinned SHA behind HEAD -> `/spec-sync-issues <story-id>`.

Do not modify any file in this command.
