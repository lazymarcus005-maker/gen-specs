#!/usr/bin/env python3
"""CLI wrapper around lib/state_store.py -- inspect and mutate .state/state.json.

Usage:
    python state.py --story <dir> show
    python state.py --story <dir> next                       # print next unstarted stage, or "done"
    python state.py --story <dir> start-stage <stage>
    python state.py --story <dir> finish-stage <stage> <passed|failed> [--error MSG] [--changed a.md,b.md]
    python state.py --story <dir> set-blocking Q-001,Q-002
    python state.py --story <dir> invalidate path/a.md,path/b.md

This is the mechanical state layer /spec-run's orchestrator drives --
subagents never touch .state/ directly.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import state_store as ss  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--story", required=True, type=Path)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("show")
    sub.add_parser("next")

    p_start = sub.add_parser("start-stage")
    p_start.add_argument("stage", choices=ss.STAGES)

    p_finish = sub.add_parser("finish-stage")
    p_finish.add_argument("stage", choices=ss.STAGES)
    p_finish.add_argument("status", choices=["passed", "failed"])
    p_finish.add_argument("--error", default=None)
    p_finish.add_argument("--changed", default="", help="comma-separated changed artifact paths")
    p_finish.add_argument("--model", default=None)

    p_block = sub.add_parser("set-blocking")
    p_block.add_argument("ids", help="comma-separated Q- ids, or empty string to clear")

    p_inv = sub.add_parser("invalidate")
    p_inv.add_argument("paths", help="comma-separated artifact paths")

    args = parser.parse_args()
    story_root = args.story.resolve()
    if not story_root.is_dir():
        parser.error(f"not a directory: {story_root}")

    if args.cmd == "show":
        print(__import__("json").dumps(ss.load_state(story_root), indent=2))
        return 0

    if args.cmd == "next":
        state = ss.load_state(story_root)
        stage = ss.next_stage(state)
        print(stage or "done")
        return 0

    if args.cmd == "start-stage":
        ss.start_stage(story_root, args.stage)
        print(f"started {args.stage}")
        return 0

    if args.cmd == "finish-stage":
        changed = [c for c in args.changed.split(",") if c]
        ss.finish_stage(story_root, args.stage, args.status, changed_artifacts=changed, error=args.error, model=args.model)
        print(f"{args.stage}: {args.status}")
        return 0

    if args.cmd == "set-blocking":
        ids = [i for i in args.ids.split(",") if i]
        ss.set_blocking_questions(story_root, ids)
        print(f"blocking questions: {ids or 'none'}")
        return 0

    if args.cmd == "invalidate":
        paths = [p for p in args.paths.split(",") if p]
        ss.invalidate_artifacts(story_root, paths)
        print(f"invalidated: {paths}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
