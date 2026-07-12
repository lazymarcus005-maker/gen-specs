#!/usr/bin/env python3
"""Register source documents into sources.yml (rewrite-prompt.md section 2).

Two modes:

1. Register one or more files (deterministic part: ID, checksum, precedence
   lookup, timestamp, YAML append). Category is NOT guessed -- the caller
   (the /spec-add command, driven by the agent) must classify each file;
   that judgment call belongs to the LLM, not a heuristic.

       python add_source.py --story <dir> <file1> [<file2> ...] \\
           --category srs [--precedence N] [--related-service S] \\
           [--related-feature F] [--confidence high|medium|low] [--notes TEXT]

   Text formats (.md .txt .yml .yaml .json .sql .mmd) are cached verbatim
   to .cache/<SRC-ID>.txt and marked status=extracted immediately -- no LLM
   needed to "extract" plain text. Binary formats (.pdf .docx .doc .png
   .jpg .jpeg) are registered with status=registered; the agent must read
   them itself and then call --mark-extracted.

2. Mark a previously-registered binary source as extracted, after the
   agent has written its own .cache/<SRC-ID>.txt:

       python add_source.py --story <dir> --mark-extracted SRC-003 \\
           [--confidence low] [--notes "scanned PDF, low OCR confidence"]

Exit code 0 on success, 1 on error (e.g. file not found, bad category).
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import state_store as ss  # noqa: E402
from lib.spec_common import load_yaml  # noqa: E402
import yaml  # noqa: E402

TEXT_EXTENSIONS = {".md", ".txt", ".yml", ".yaml", ".json", ".sql", ".mmd"}

VALID_CATEGORIES = {
    "srs", "user-story", "acceptance-criteria", "business-requirement",
    "openapi", "db-schema", "dependency-spec", "diagram", "error-catalog",
    "security-requirement", "convention", "mock", "source-code", "other",
}

# Matches manifest.schema.json / rewrite-prompt.md section 1 precedence order.
CATEGORY_PRECEDENCE = {
    "srs": 1, "user-story": 1, "acceptance-criteria": 1, "business-requirement": 1,
    "openapi": 2, "db-schema": 2, "dependency-spec": 2, "error-catalog": 2,
    "security-requirement": 2, "mock": 2, "source-code": 2,
    "diagram": 3,
    "convention": 4,
    "other": 5,
}


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return f"sha256:{h.hexdigest()}"


def next_source_id(sources: list[dict]) -> str:
    max_n = 0
    for s in sources:
        m = re.match(r"SRC-(\d+)", s.get("id", ""))
        if m:
            max_n = max(max_n, int(m.group(1)))
    return f"SRC-{max_n + 1:03d}"


def load_sources(story_root: Path) -> list[dict]:
    path = story_root / "sources.yml"
    return load_yaml(path) or []


def save_sources(story_root: Path, sources: list[dict]) -> None:
    path = story_root / "sources.yml"
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(sources, f, allow_unicode=True, sort_keys=False)


def register_file(
    story_root: Path,
    file_path: Path,
    category: str,
    precedence: int | None,
    related_service: str | None,
    related_feature: str | None,
    confidence: str,
    notes: str,
) -> dict:
    if not file_path.exists():
        raise FileNotFoundError(f"source file not found: {file_path}")
    if category not in VALID_CATEGORIES:
        raise ValueError(f"invalid category '{category}', must be one of {sorted(VALID_CATEGORIES)}")

    sources = load_sources(story_root)
    src_id = next_source_id(sources)
    resolved_precedence = precedence if precedence is not None else CATEGORY_PRECEDENCE[category]

    is_text = file_path.suffix.lower() in TEXT_EXTENSIONS
    status = "registered"
    if is_text:
        cache_dir = story_root / ".cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        text = file_path.read_text(encoding="utf-8", errors="replace")
        (cache_dir / f"{src_id}.txt").write_text(text, encoding="utf-8")
        status = "extracted"

    entry = {
        "id": src_id,
        "filename": file_path.name,
        "category": category,
        "precedence": resolved_precedence,
        "checksum": sha256_of(file_path),
        "importedAt": ss.now_iso(),
        "status": status,
        "relatedService": related_service or "",
        "relatedFeature": related_feature or "",
        "confidence": confidence,
        "notes": notes,
    }
    sources.append(entry)
    save_sources(story_root, sources)
    ss.append_log(story_root, {"event": "source-registered", "sourceId": src_id, "status": status})
    return entry


def mark_extracted(story_root: Path, source_id: str, confidence: str | None, notes: str | None) -> dict:
    sources = load_sources(story_root)
    for s in sources:
        if s["id"] == source_id:
            s["status"] = "extracted"
            if confidence:
                s["confidence"] = confidence
            if notes:
                s["notes"] = notes
            save_sources(story_root, sources)
            ss.append_log(story_root, {"event": "source-extracted", "sourceId": source_id})
            return s
    raise KeyError(f"source not found: {source_id}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--story", required=True, type=Path)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--category", choices=sorted(VALID_CATEGORIES))
    parser.add_argument("--precedence", type=int, default=None)
    parser.add_argument("--related-service", default=None)
    parser.add_argument("--related-feature", default=None)
    parser.add_argument("--confidence", choices=["high", "medium", "low"], default="high")
    parser.add_argument("--notes", default="")
    parser.add_argument("--mark-extracted", metavar="SRC_ID", default=None)
    args = parser.parse_args()

    story_root = args.story.resolve()
    if not story_root.is_dir():
        parser.error(f"not a directory: {story_root}")

    if args.mark_extracted:
        try:
            entry = mark_extracted(story_root, args.mark_extracted, args.confidence, args.notes or None)
        except KeyError as exc:
            print(f"ERROR: {exc}")
            return 1
        print(f"marked extracted: {entry['id']}")
        return 0

    if not args.files:
        parser.error("no files given (or use --mark-extracted SRC_ID)")
    if not args.category:
        parser.error("--category is required when registering files")

    for file_path in args.files:
        try:
            entry = register_file(
                story_root,
                file_path,
                args.category,
                args.precedence,
                args.related_service,
                args.related_feature,
                args.confidence,
                args.notes,
            )
        except (FileNotFoundError, ValueError) as exc:
            print(f"ERROR: {exc}")
            return 1
        print(f"registered {entry['id']}: {entry['filename']} (category={entry['category']}, status={entry['status']})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
