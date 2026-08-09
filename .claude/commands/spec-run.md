---
description: Run the API Spec Pipeline for a story, resuming from its last passed stage
argument-hint: [story-id]
---

Drive the story workspace through the pipeline stages (rewrite-prompt.md section 3): `ingest → extract → analyze → answer → generate → validate`. All six stages are implemented.

When using a mid-tier model (e.g. Qwen 35B Q4), validation failures are often shallow (key order, table format). The retry loop below includes the error verbatim in the re-dispatch so the model can fix the specific issue without a full re-run.

Story id: `$ARGUMENTS` (optional). If omitted, look for a single `story-*-specs/` directory in the repo root; if there are zero or more than one, ask the user which story to run.

You (the main assistant) are the orchestrator. Do not delegate orchestration itself to a subagent -- you need to talk to the user when the pipeline stops. Use the Agent tool to dispatch the `extractor`, `gap-analyzer`, `contract-writer`, and `spec-writer` subagents for the actual content work.

## Loop

1. Resolve the story workspace path: `story-<digits>-specs`.
2. Run `python scripts/state.py --story <dir> next` to find the next unpassed stage.
3. If it prints `done`, all six stages have passed -- report the story is fully processed (point the user at `/spec-status`) and stop.
4. Otherwise, run the stage below, then loop back to step 2.

## Stage: ingest

1. `python scripts/state.py --story <dir> start-stage ingest`
2. `python scripts/check_ingest_ready.py --story <dir>`
3. If it fails (non-zero exit): run `python scripts/state.py --story <dir> finish-stage ingest failed --error "<summary of unready sources>"`, then **stop** and tell the user which sources still need extraction -- point them at `/spec-add --mark-extracted` for binary sources, or `/spec-add` if `sources.yml` is empty. Do not try to extract the sources yourself in this stage; that judgment call belongs to `/spec-add`.
4. If it passes: `python scripts/state.py --story <dir> finish-stage ingest passed`.

## Stage: extract

1. `python scripts/state.py --story <dir> start-stage extract`
2. Dispatch the `extractor` subagent via the Agent tool (`subagent_type: extractor`, `run_in_background: false` since you need its result before continuing). Give it a self-contained prompt: the story workspace path, and an instruction to read `sources.yml` + `.cache/SRC-*.txt` + any existing `requirements.yml`, then write `requirements.yml` per its role instructions.
3. After it returns, run:
   - `python scripts/validate_schema.py --story <dir>`
   - `python scripts/check_links.py --story <dir>`
4. If either fails: `python scripts/state.py --story <dir> finish-stage extract failed --error "<summary>"`. Finish the stage as failed, then re-dispatch the extractor subagent with the validation errors included in the prompt (prefixed with: 'Your previous output failed validation with these errors: <errors>. Re-write the file fixing ONLY these problems. Do not change anything else.'). Retry up to 3 times total for that stage. Only after 3 consecutive failures, stop and escalate to the user with the diff of all attempts.
5. If both pass: `python scripts/state.py --story <dir> finish-stage extract passed --changed requirements.yml`.

## Stage: analyze

1. `python scripts/state.py --story <dir> start-stage analyze`
2. Dispatch the `gap-analyzer` subagent via the Agent tool (`subagent_type: gap-analyzer`, foreground). Give it the story workspace path and an instruction to read `requirements.yml` + `.cache/SRC-*.txt` + any existing `questions.yml`, then write `questions.yml` per its role instructions.
3. After it returns, run:
   - `python scripts/validate_schema.py --story <dir>`
   - `python scripts/check_links.py --story <dir>`
4. If either fails: `python scripts/state.py --story <dir> finish-stage analyze failed --error "<summary>"`. Finish the stage as failed, then re-dispatch the gap-analyzer subagent with the validation errors included in the prompt (prefixed with: 'Your previous output failed validation with these errors: <errors>. Re-write the file fixing ONLY these problems. Do not change anything else.'). Retry up to 3 times total for that stage. Only after 3 consecutive failures, stop and escalate to the user with the diff of all attempts.
5. If both pass:
   - Collect open blocking question ids: entries in `questions.yml` with `priority: blocking` and `status: open`.
   - `python scripts/state.py --story <dir> finish-stage analyze passed --changed questions.yml`
   - `python scripts/state.py --story <dir> set-blocking <comma-separated-ids-or-empty>`
   - Report the questions to the user directly in your response (id, priority, question text, recommended option if any) -- this is the point where the pipeline needs the user's input. Tell them to answer via `/spec-answer <story-id> <q-id> <answer>`.

## Stage: answer

This stage represents "wait for the user to clear blocking questions, then let the pipeline continue" -- it does not generate anything itself.

1. `python scripts/state.py --story <dir> start-stage answer`
2. Read `questions.yml`. If any entry has `priority: blocking` and `status: open`:
   - `python scripts/state.py --story <dir> finish-stage answer failed --error "N blocking question(s) still open"`
   - List the open blocking questions to the user (same format as the analyze stage) and **stop**. Do not proceed to generate with unresolved blocking questions -- `important`/`optional` open questions do not block this stage, only `blocking` ones do (rewrite-prompt.md section 11: "ห้ามประกาศ codegen-ready หากยังมี blocking question", which starts here, not just at the final gate).
3. If none are open and blocking: `python scripts/state.py --story <dir> finish-stage answer passed`.

## Stage: generate

Two sub-steps: contract-writer decides structure once, then spec-writer runs once per API. Neither sub-step is a separate entry in `.state/state.json` -- both happen inside this one `generate` stage.

1. `python scripts/state.py --story <dir> start-stage generate`
2. Dispatch the `contract-writer` subagent (foreground) with the story workspace path. It decides service/API boundaries and writes `services/*/contract.openapi.yml`, updates `manifest.yml`'s `services`/`serviceGenerationOrder`/`gateway`, and may backfill `requirements.yml`'s `impactedServices`.
3. After it returns, run `python scripts/validate_schema.py --story <dir>`. If it fails: `finish-stage generate failed --error "<summary>"`. Finish the stage as failed, then re-dispatch the contract-writer subagent with the validation errors included in the prompt (prefixed with: 'Your previous output failed validation with these errors: <errors>. Re-write the file fixing ONLY these problems. Do not change anything else.'). Retry up to 3 times total for that stage. Only after 3 consecutive failures, stop and escalate to the user with the diff of all attempts.
4. Read the resulting `manifest.yml` to get the full list of APIs (service id + api id + path). For **each** API, dispatch the `spec-writer` subagent (foreground, one invocation per API -- do not batch multiple APIs into one dispatch; this is the context-narrowing rule from HANDOFF.md section 3). Give it: the story workspace path, the API's `apiId`/`operationId`/`method`/`route`/service, and remind it to check `questions.yml` for open questions affecting it (-> `blockedBy`).
   - If a `contract-writer` regeneration only invalidated specific APIs (check `.state/state.json` `invalidatedArtifacts`), only re-dispatch `spec-writer` for those APIs, not all of them -- rewrite-prompt.md section 11 forbids regenerating everything for a small change.
5. After all `spec-writer` dispatches finish, run:
   - `python scripts/validate_schema.py --story <dir>`
   - `python scripts/check_links.py --story <dir>`
   - `python scripts/check_budget.py --story <dir>` (pass `--profile $MODEL_PROFILE` if the env var is set)
6. If any fail: `finish-stage generate failed --error "<summary>"`. Finish the stage as failed, then re-dispatch only the specific API(s) whose output failed with the validation errors included in the prompt (prefixed with: 'Your previous output failed validation with these errors: <errors>. Re-write the file fixing ONLY these problems. Do not change anything else.'). Retry up to 3 times total for that stage. Only after 3 consecutive failures, stop and escalate to the user with the diff of all attempts. Do not restart the whole generate stage from scratch on retry.
7. If all pass: `python scripts/state.py --story <dir> finish-stage generate passed --changed <comma-separated changed files>`.

## Stage: validate

1. `python scripts/state.py --story <dir> start-stage validate`
2. Run, in order: `check_links.py`, `check_budget.py` (pass `--profile $MODEL_PROFILE` if the env var is set, so the budget gate uses the same limits as the generate stage), then `python scripts/readiness.py --story <dir> --write` (pass `--profile $MODEL_PROFILE` likewise if set; this writes `validation-report.yml` and updates `manifest.yml` service/gateway `status` fields).
3. If `check_links.py` or `check_budget.py` failed: `finish-stage validate failed --error "<summary>"`, show errors, stop -- these are mechanical failures the generate stage should have caught; report which API needs a `spec-writer`/`contract-writer` re-dispatch to fix.
4. If both passed (regardless of what `readiness.py` reports -- readiness gates are a business-completeness question, not a validation-mechanics failure): `python scripts/state.py --story <dir> finish-stage validate passed --changed validation-report.yml,manifest.yml`.
5. Report the readiness result to the user: overall `status` from `validation-report.yml`, which services are `ready` vs `blocked` and why (the specific failing gates), and gateway status if applicable. If `codegen-ready`, tell the user the spec package is ready to hand to a code generator (point at `manifest.yml` as the entry point). If blocked, list exactly what's needed to unblock (usually: answer more questions, or a specific gate's missing detail) and suggest running `/spec-answer` or re-running `/spec-run` after fixing sources.

## General rules

- Never call `finish-stage passed` without having actually run the corresponding validation commands above -- the state file is the source of truth for what's safe to resume from, so a false "passed" corrupts resumability.
- If a subagent's output fails schema/link validation THREE times in a row for the same stage, stop and escalate to the user. On the 2nd and 3rd retries, include the validation errors verbatim in the re-dispatch prompt so the subagent can fix ONLY the reported issue, prefixed with: 'Your previous output failed validation with these errors: <errors>. Re-write the file fixing ONLY these problems. Do not change anything else.'
- Do not skip stages. Do not run `generate` logic by hand because `analyze` looks "done enough."
