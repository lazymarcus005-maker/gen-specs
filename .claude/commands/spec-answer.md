---
description: Record a decision answering an open question in a story workspace
argument-hint: <story-id> <question-id> <decision text or option letter>
---

Record the user's answer to an open question, per rewrite-prompt.md sections 5.2/5.3.

Arguments: `$ARGUMENTS` -- first token is the story id, second is the question id (e.g. `Q-001`), the rest is the decision (either free text, or a single option letter like `A` if the question listed options).

Steps:

1. Resolve the story workspace: `story-<digits>-specs`.
2. Read `<story>/questions.yml` and find the question. If it doesn't exist, tell the user and stop. If its `status` is already `answered`, **do not silently re-answer it** -- show the user the existing decision and ask them to confirm they want to override before proceeding (this is a confirmed decision; rewrite-prompt.md section 11 forbids changing it without deliberate action).
3. If the question had `options` and the user gave a letter, resolve it to the option's `value` text for the decision record, and pass `--option <letter>`. If free text, don't pass `--option`.
4. Run:
   ```
   python scripts/answer_question.py --story story-<digits>-specs --question <Q-id> --decision "<resolved decision text>" --answered-by user [--option <letter>]
   ```
   This is the deterministic part -- it assigns the DEC-ID, figures out which already-generated artifacts (if any) the decision invalidates, reopens the `generate`/`validate` pipeline stages if they'd already passed, and clears the question from the blocking list if it's now fully answered. Do not hand-edit `decisions.yml`, `questions.yml`, or `.state/state.json` yourself.
5. Run `python scripts/validate_schema.py --story story-<digits>-specs` to confirm the updated files are still schema-valid.
6. Report to the user:
   - The decision that was recorded (DEC-id).
   - Which artifacts (if any) were invalidated and will be regenerated on the next `/spec-run`.
   - How many blocking questions remain open. If zero, tell them `/spec-run` can proceed past `analyze`.

Do not regenerate any artifact yourself in this command -- invalidation only marks what's stale; actually regenerating it is `/spec-run`'s `generate` stage (not yet implemented as of this step -- see HANDOFF.md).
