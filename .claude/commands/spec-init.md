---
description: Initialize a new API Spec Pipeline story workspace
argument-hint: <story-id>
---

Initialize a story workspace for the API Spec Pipeline (see rewrite-prompt.md and HANDOFF.md for the full design).

Story id: `$ARGUMENTS`

Steps:

1. Run:
   ```
   python scripts/init_story.py --story-id $ARGUMENTS
   ```
   from the repo root. This is a deterministic script -- it creates `story-<id>-specs/` with empty `sources.yml`, `requirements.yml`, `questions.yml`, `decisions.yml`, a skeleton `manifest.yml`, and `.state/state.json` at stage `ingest`. Do not hand-author these files yourself; the script owns their exact shape so they stay schema-valid.

2. If the script errors because the workspace already exists, **stop and ask the user** whether they meant to resume an existing story (point them at `/spec-status`) or intended a different story id. Do not pass `--force` without the user confirming they want to reuse the directory.

3. On success, report the created path and tell the user the next step is `/spec-add <files...>` to register source documents (SRS, User Story, OpenAPI, diagrams, etc.).

Do not create any files under `story-<id>-specs/` by hand in this command -- registering sources and extracting requirements are separate stages (`/spec-add`, then `/spec-run`).
