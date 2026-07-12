---
description: Register source documents into a story workspace
argument-hint: <story-id> <file...>
---

Register one or more source documents into an existing story workspace, per rewrite-prompt.md section 2.

Arguments: `$ARGUMENTS` -- the first token is the story id (e.g. `1234` or `STORY-1234`), the rest are file paths to register. The workspace directory is `story-<digits>-specs/`.

Steps:

1. Resolve the story workspace directory from the story id. If it does not exist, stop and tell the user to run `/spec-init <story-id>` first.

2. For **each** file path given:

   a. **Classify the category yourself** -- do not guess mechanically from extension alone; read enough of the file to judge its role, using this list (rewrite-prompt.md section 2): `srs`, `user-story`, `acceptance-criteria`, `business-requirement`, `openapi`, `db-schema`, `dependency-spec`, `diagram`, `error-catalog`, `security-requirement`, `convention`, `mock`, `source-code`, `other`. This choice determines the source's precedence (SRS/User Story/Acceptance Criteria/Business Requirement always outrank technical sources -- see rewrite-prompt.md section 1, Governing Principles). Get this right; it is not a cosmetic label.

   b. Register the deterministic parts by running:
      ```
      python scripts/add_source.py --story story-<digits>-specs "<file>" --category <category> [--related-service <svc>] [--related-feature <feature>] [--confidence high|medium|low] [--notes "<note>"]
      ```
      This assigns the SRC-ID, computes the checksum, looks up precedence, and appends to `sources.yml`. Do not hand-edit `sources.yml` yourself.

   c. The script auto-extracts text files (`.md .txt .yml .yaml .json .sql .mmd`) into `.cache/<SRC-ID>.txt` and marks them `extracted` -- nothing more to do for those.

   d. For binary formats (`.pdf .docx .doc .png .jpg .jpeg`), the script leaves status `registered`. You must then:
      - Read the file yourself (the Read tool handles PDF and images directly; use the docx skill for `.docx`/`.doc`).
      - Write the extracted text to `story-<digits>-specs/.cache/<SRC-ID>.txt` (find the SRC-ID from the script's output or `sources.yml`).
      - Run `python scripts/add_source.py --story story-<digits>-specs --mark-extracted <SRC-ID> --confidence <level> --notes "<how it was extracted>"`. Use `confidence: low` for scanned/OCR'd content or diagrams described in prose, since image extraction quality is lower than native text (see HANDOFF.md section 6).

3. After all files are registered, run:
   ```
   python scripts/validate_schema.py --story story-<digits>-specs
   ```
   to confirm `sources.yml` is still schema-valid.

4. Report a short summary: how many sources registered, their categories and precedence, and which ones still need review (low confidence or `registered`-but-not-yet-`extracted`).

Do not proceed to requirement extraction in this command -- that is `/spec-run`'s job.
