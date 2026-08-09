#!/usr/bin/env python3
"""Validate spec-pipeline YAML artifacts against their JSON Schemas.

Usage:
    python validate_schema.py <file1> [file2 ...]
    python validate_schema.py --story <story-dir>      # validate every schema-backed file in the story
    python validate_schema.py --all                    # validate every story-*-specs/ under repo root

Only files with a known schema (sources.yml, requirements.yml, questions.yml,
decisions.yml, manifest.yml, codegen.yml) are checked. Files without a schema
(spec.md, mapping.md, contract.openapi.yml, gateway-spec.md, diagrams/*.mmd)
are silently skipped -- their consistency is check_links.py's job.

Exit code 0 = all checked files valid. Exit code 1 = at least one violation.
Prints one line per violation: "<file>: <json-path>: <message>"
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.spec_common import (  # noqa: E402
    REPO_ROOT,
    find_story_dirs,
    load_yaml,
    schema_for_file,
)


def validate_file(path: Path) -> list[str]:
    schema_path = schema_for_file(path)
    if schema_path is None:
        return []
    if not schema_path.exists():
        return [f"{path}: no schema found at {schema_path} (schema catalog out of date)"]

    schema = load_yaml(schema_path) if schema_path.suffix in (".yml", ".yaml") else __import__("json").loads(
        schema_path.read_text(encoding="utf-8")
    )

    try:
        data = load_yaml(path)
    except Exception as exc:  # noqa: BLE001
        return [f"{path}: failed to parse YAML: {exc}"]

    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
    out = []
    for err in errors:
        json_path = "/".join(str(p) for p in err.absolute_path) or "<root>"
        line = f"{path}: {json_path}: {err.message}"
        if err.validator == "additionalProperties" and isinstance(err.validator_value, bool):
            # jsonschema's message already names the offending extra properties,
            # but make the hint explicit for mid-tier LLMs: list which keys were
            # unexpected at this location.
            schema_props = (
                err.schema.get("properties", {}) if isinstance(err.schema, dict) else {}
            )
            extras = sorted(
                p for p in (err.instance.keys() if isinstance(err.instance, dict) else [])
                if p not in schema_props
            )
            if extras:
                line += f" -- extra properties found: {', '.join(extras)}"
        out.append(line)
    return out


def collect_schema_backed_files(story_root: Path) -> list[Path]:
    files = []
    for name in ("sources.yml", "requirements.yml", "questions.yml", "decisions.yml", "manifest.yml"):
        candidate = story_root / name
        if candidate.exists():
            files.append(candidate)
    files.extend(sorted(story_root.rglob("codegen.yml")))
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", type=Path, help="Explicit files to validate")
    parser.add_argument("--story", type=Path, help="Validate all schema-backed files in this story directory")
    parser.add_argument("--all", action="store_true", help="Validate every story-*-specs/ under repo root")
    args = parser.parse_args()

    targets: list[Path] = list(args.files)

    if args.story:
        targets.extend(collect_schema_backed_files(args.story))
    if args.all:
        for story_dir in find_story_dirs(REPO_ROOT):
            targets.extend(collect_schema_backed_files(story_dir))

    if not targets:
        parser.error("no files to validate: pass file paths, --story <dir>, or --all")

    all_errors: list[str] = []
    checked = 0
    for path in targets:
        if not path.exists():
            all_errors.append(f"{path}: file does not exist")
            continue
        if schema_for_file(path) is None:
            continue  # no schema for this file type -- not an error
        checked += 1
        all_errors.extend(validate_file(path))

    if all_errors:
        for line in all_errors:
            print(line)
        print(f"\nFAILED: {len(all_errors)} violation(s) across {checked} schema-backed file(s) checked")
        return 1

    print(f"OK: {checked} schema-backed file(s) valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
