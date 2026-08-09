#!/usr/bin/env python3
"""Anti-invention guard for the API Spec Pipeline (issue #1, item 4).

Compares requirements.yml against the source cache files (.cache/SRC-*.txt)
and flags requirements whose `statement` does not appear -- even fuzzily -- in
any source. This catches mid-tier LLMs inventing requirements instead of
admitting a gap and creating a question for it.

A requirement is flagged only when, across every source file, the best
token-overlap ratio between its normalized statement and the normalized
source text falls below the threshold (default 0.4). Requirements already
marked `status: needs-confirmation` or `status: conflicted` are skipped --
those are known gaps, not inventions.

Usage:
    python check_no_invent.py --story <story-dir> [--threshold 0.4]

Exit code 0 = nothing flagged (or nothing to check). Exit code 1 = at least
one requirement looks invented.
"""
from __future__ import annotations

import argparse
import re
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.spec_common import load_yaml  # noqa: E402

DEFAULT_THRESHOLD = 0.4
SKIP_STATUSES = {"needs-confirmation", "conflicted"}

_PUNCT_TABLE = str.maketrans({c: " " for c in string.punctuation})


def normalize(text: str) -> str:
    """Lowercase, replace punctuation with spaces, collapse whitespace."""
    if not text:
        return ""
    text = text.lower().translate(_PUNCT_TABLE)
    return re.sub(r"\s+", " ", text).strip()


def token_overlap(req_tokens: set[str], src_tokens: set[str]) -> float:
    if not req_tokens:
        return 0.0
    overlap = len(req_tokens & src_tokens)
    return overlap / len(req_tokens)


def best_overlap(statement: str, source_texts: list[str]) -> float:
    req_tokens = set(normalize(statement).split())
    if not req_tokens:
        return 0.0
    best = 0.0
    for src in source_texts:
        src_tokens = set(normalize(src).split())
        ratio = token_overlap(req_tokens, src_tokens)
        if ratio > best:
            best = ratio
    return best


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--story", required=True, type=Path, help="Story workspace directory")
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_THRESHOLD,
        help=f"Token-overlap ratio below which a requirement is flagged (default {DEFAULT_THRESHOLD})",
    )
    args = parser.parse_args()

    story_root = args.story.resolve()
    if not story_root.is_dir():
        parser.error(f"not a directory: {story_root}")

    req_path = story_root / "requirements.yml"
    cache_dir = story_root / ".cache"

    if not req_path.exists() or not cache_dir.is_dir():
        print("nothing to check")
        return 0

    source_files = sorted(cache_dir.glob("SRC-*.txt"))
    if not source_files:
        print("nothing to check")
        return 0

    try:
        requirements = load_yaml(req_path) or []
    except Exception as exc:  # noqa: BLE001
        print(f"{req_path}: failed to parse YAML: {exc}")
        return 1

    source_texts = []
    for src_file in source_files:
        try:
            source_texts.append(src_file.read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:  # noqa: BLE001
            print(f"{src_file}: failed to read: {exc}")
            return 1

    flagged = 0
    for req in requirements:
        if not isinstance(req, dict):
            continue
        req_id = req.get("id", "<unknown>")
        status = req.get("status")
        if status in SKIP_STATUSES:
            continue
        statement = req.get("statement", "")
        if not statement:
            continue
        ratio = best_overlap(statement, source_texts)
        if ratio < args.threshold:
            print(
                f"{req_id}: statement overlap {ratio:.2f} below {args.threshold}"
                " -- possible invention (should be a question instead)"
            )
            flagged += 1

    if flagged:
        print(f"\nFAILED: {flagged} requirement(s) look invented")
        return 1

    print(f"OK: {len(requirements)} requirement(s) checked, none flagged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())