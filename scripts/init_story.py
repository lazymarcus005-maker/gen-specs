#!/usr/bin/env python3
"""Initialize a new story workspace: story-<id>-specs/ per rewrite-prompt.md
section 4, with empty registries, a skeleton manifest.yml, and .state/.

Usage:
    python init_story.py --story-id 1234
    python init_story.py --story-id STORY-1234 [--root .] [--force]

storyId must match STORY-[0-9]{3,} (see schemas/manifest.schema.json) --
this is the ID everything downstream (manifest, state) is keyed on.

Exit code 0 on success. Exit code 1 if the workspace already exists and
--force was not passed (existing work is never silently overwritten).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import state_store as ss  # noqa: E402
import yaml  # noqa: E402

STORY_ID_RE = re.compile(r"^[0-9]{3,}$")


def normalize_story_id(raw: str) -> str:
    raw = raw.strip()
    if raw.upper().startswith("STORY-"):
        raw = raw[len("STORY-"):]
    if not STORY_ID_RE.match(raw):
        raise ValueError(
            f"invalid story id '{raw}': must be numeric with at least 3 digits "
            f"(e.g. 1234), producing storyId STORY-1234"
        )
    return raw


def write_yaml(path: Path, data) -> None:
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def init_workspace(root: Path, story_id_raw: str, force: bool) -> Path:
    digits = normalize_story_id(story_id_raw)
    story_id = f"STORY-{digits}"
    story_root = root / f"story-{digits}-specs"

    if story_root.exists() and not force:
        raise FileExistsError(f"workspace already exists: {story_root} (pass --force to reuse)")

    for sub in ("diagrams", "gateway", "services", ".cache"):
        (story_root / sub).mkdir(parents=True, exist_ok=True)

    write_yaml(story_root / "sources.yml", [])
    write_yaml(story_root / "requirements.yml", [])
    write_yaml(story_root / "questions.yml", [])
    write_yaml(story_root / "decisions.yml", [])
    write_yaml(
        story_root / "manifest.yml",
        {
            "storyId": story_id,
            "status": "in-progress",
            "gateway": {"affected": False},
            "services": [],
            "serviceGenerationOrder": [],
            "sharedContext": {},
            "openQuestions": [],
        },
    )

    ss.save_state(story_root, ss.init_state(story_id))
    ss.append_log(story_root, {"event": "workspace-initialized", "storyId": story_id})

    return story_root


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--story-id", required=True)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--force", action="store_true", help="reuse an existing workspace directory")
    args = parser.parse_args()

    try:
        story_root = init_workspace(args.root.resolve(), args.story_id, args.force)
    except (ValueError, FileExistsError) as exc:
        print(f"ERROR: {exc}")
        return 1

    print(f"initialized workspace: {story_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
