#!/usr/bin/env python3
"""Enforce the size budget from rewrite-prompt.md section 1 (Governing
Principles, item 5):

  * a single artifact file must not exceed ~1500 tokens
  * the full context bundle for one API (the files listed in its
    codegen.yml `readOrder`) must not exceed ~6000 tokens combined

Token counts are a cheap ~4-chars/token estimate -- good enough for a
budget *warning* gate, not a billing calculation. When a file is over
budget, the fix is to split the artifact into a smaller unit, not to
compress the prose.

Usage:
    python check_budget.py --story <story-dir> [--per-file N] [--per-bundle N]

Exit code 0 = within budget. Exit code 1 = at least one violation.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.spec_common import estimate_tokens, iter_artifact_files, load_yaml, rel  # noqa: E402

DEFAULT_PER_FILE_LIMIT = 1500
DEFAULT_PER_BUNDLE_LIMIT = 6000


def check_per_file(story_root: Path, limit: int) -> list[str]:
    errors = []
    for path in iter_artifact_files(story_root):
        tokens = estimate_tokens(path.read_text(encoding="utf-8", errors="replace"))
        if tokens > limit:
            errors.append(
                f"{rel(path, story_root)}: {tokens} tokens (est.) exceeds per-file budget "
                f"of {limit} -- split into a smaller artifact, do not just shorten the prose"
            )
    return errors


def check_bundles(story_root: Path, limit: int) -> list[str]:
    errors = []
    for codegen_file in sorted(story_root.rglob("codegen.yml")):
        try:
            data = load_yaml(codegen_file)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{rel(codegen_file, story_root)}: failed to parse: {exc}")
            continue

        read_order = (data or {}).get("readOrder", [])
        if not read_order:
            continue

        total = 0
        missing = []
        for entry in read_order:
            resolved = (codegen_file.parent / entry).resolve()
            if not resolved.exists():
                missing.append(entry)
                continue
            total += estimate_tokens(resolved.read_text(encoding="utf-8", errors="replace"))

        api_id = data.get("apiId", rel(codegen_file, story_root))
        for entry in missing:
            errors.append(f"{rel(codegen_file, story_root)}: readOrder entry not found -> {entry}")

        if total > limit:
            errors.append(
                f"{rel(codegen_file, story_root)}: {api_id} context bundle is {total} tokens (est.), "
                f"exceeds budget of {limit} -- split this API into smaller units"
            )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--story", required=True, type=Path)
    parser.add_argument("--per-file", type=int, default=DEFAULT_PER_FILE_LIMIT)
    parser.add_argument("--per-bundle", type=int, default=DEFAULT_PER_BUNDLE_LIMIT)
    args = parser.parse_args()

    story_root = args.story.resolve()
    if not story_root.is_dir():
        parser.error(f"not a directory: {story_root}")

    errors = check_per_file(story_root, args.per_file) + check_bundles(story_root, args.per_bundle)

    if errors:
        for line in errors:
            print(line)
        print(f"\nFAILED: {len(errors)} budget violation(s)")
        return 1

    print("OK: all files and API context bundles within budget")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
