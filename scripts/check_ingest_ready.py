#!/usr/bin/env python3
"""Gate for the 'ingest' stage: every entry in sources.yml must be status
extracted before extraction can begin (rewrite-prompt.md section 3, stage
1 -- "ลงทะเบียน source, แปลงเป็น text ที่ LLM อ่านได้").

Usage:
    python check_ingest_ready.py --story <story-dir>

Exit code 0 = all sources extracted (or sources.yml is empty, which is
its own problem -- reported as a warning, not a failure, since an empty
workspace right after /spec-init is valid). Exit code 1 = at least one
source is still 'registered' (binary source awaiting agent extraction)
or 'failed'.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.spec_common import load_yaml  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--story", required=True, type=Path)
    args = parser.parse_args()

    story_root = args.story.resolve()
    sources_file = story_root / "sources.yml"
    if not sources_file.exists():
        print("ERROR: sources.yml not found -- run /spec-init first")
        return 1

    sources = load_yaml(sources_file) or []
    if not sources:
        print("WARNING: sources.yml is empty -- register sources with /spec-add before ingest can pass")
        return 1

    not_ready = [s for s in sources if s.get("status") != "extracted"]
    if not_ready:
        for s in not_ready:
            print(f"{s['id']}: {s['filename']} -- status={s.get('status')} (needs extraction)")
        print(f"\nFAILED: {len(not_ready)} source(s) not yet extracted")
        return 1

    print(f"OK: all {len(sources)} source(s) extracted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
