---
description: Run a code-generation acceptance test for one API using a mid-tier model (Qwen 35B Q4), proving DoD #12
argument-hint: <story-id> [apiId]
---

Run the codegen acceptance test for one API of a story's spec package. This proves DoD #12 of rewrite-prompt.md: a mid-tier LLM reads `manifest.yml` + the readOrder files of one API and generates code matching behavior/mapping/validation/errors without opening the original source documents.

Arguments: `$ARGUMENTS` -- first token is the story id, optional second token is the apiId to test. If the second token is omitted and the story has exactly one API, use it; if it has more than one, list them and ask the user which to test.

Steps:

1. Resolve the story workspace: `story-<digits>-specs`. If it doesn't exist, tell the user to run the pipeline first (`/spec-init` then `/spec-add` then `/spec-run`).

2. Read `<story>/manifest.yml`. If `status` is not `codegen-ready`, stop and tell the user to finish `/spec-run <story-id>` first -- this test only runs against a spec package that has passed the readiness gates.

3. Determine the target API:
   - If `$ARGUMENTS` has a second token, use it as the `apiId`.
   - Else, collect every API id from `manifest.yml`'s `services[].apis[].id`. If exactly one, use it. If more than one, list them with their service and route, and ask the user to re-run with the apiId they want to test. If zero, stop (the manifest is malformed).

4. Create a sandbox directory for this run:
   ```
   mkdir -p .codegen-tests/<apiId>-<timestamp>
   ```
   where `<timestamp>` is the output of `date +%s` (run it with the Bash tool). The sandbox is where the `codegen-worker` subagent writes its generated files. Do NOT put it inside the story workspace -- it must stay outside the spec package so it never pollutes it.

5. Dispatch the `codegen-worker` subagent via the Agent tool (foreground, `subagent_type: codegen-worker`). Give it a self-contained prompt containing:
   - The story workspace path (absolute or repo-relative).
   - The `apiId` to generate.
   - The absolute path to the sandbox directory you just created.
   Remind it of its hard rules: read ONLY manifest.yml + the readOrder files, never `sources.yml`/`.cache/`; follow spec.md over mapping.md on conflict; write a SPEC-GAP.md and stop if information is missing; cover every Acceptance Criterion with a unit test.

6. After the subagent returns, run the deterministic evaluator:
   ```
   python scripts/eval_codegen.py --story <story-dir> --api <apiId> --sandbox <sandbox-path>
   ```
   The script always exits 0 (the score is informational) and prints a per-AC PASS/FAIL table plus a final score.

7. Report the result to the user:
   - The score (e.g. `75%`).
   - Which acceptance criteria PASSED and which FAILED, with the truncated AC text from the evaluator's table.
   - If the worker wrote a `SPEC-GAP.md`, say so explicitly and quote its contents -- this is a valid outcome, not a crash; it means the spec package has a hole to fix via `/spec-answer`.
   - If score >= 80%, say: `DoD #12 PASSED for this API`.
   - Else, list what failed and suggest fixing the spec package (the worker's SPEC-GAP notes point at what's missing) and re-running.

8. Do NOT commit the sandbox. Leave it on disk for the user to review, and mention they can `git add .codegen-tests/<apiId>-<timestamp>/` if they want to keep the generated code as an artifact (e.g. to diff against a future run after a spec change). Never `git add` it yourself without the user asking.

Do not modify any file in the story workspace in this command -- the only thing this command writes is the sandbox directory under `.codegen-tests/`, and that is written by the `codegen-worker` subagent, not by you directly.