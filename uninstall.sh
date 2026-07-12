#!/usr/bin/env bash
# Remove the API Spec Pipeline (agents, commands, scripts, schemas, hook)
# from a target project's .claude/ directory, or from ~/.claude/ (--global).
#
# Usage:
#   ./uninstall.sh                     # remove from the current directory (workspace mode)
#   ./uninstall.sh --target /path/to/project
#   ./uninstall.sh --global
#   ./uninstall.sh --dry-run           # show what would happen, change nothing
#
# Safety: only removes the exact files this installer creates (by name) --
# never globs a whole agents/ or commands/ directory, so any of your own
# custom agents/commands living alongside them are untouched. Only the
# specific hook entry referencing validate_story_write.sh is removed from
# settings.json; every other setting/hook is preserved.
#
# Story workspaces (story-*-specs/) are NEVER touched -- that is your data,
# not part of the installed tooling, and this script does not look for it.
set -euo pipefail

MODE="workspace"
TARGET_DIR="."
DRY_RUN=0

while [ $# -gt 0 ]; do
  case "$1" in
    --global) MODE="global"; shift ;;
    --target) TARGET_DIR="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help)
      sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *) echo "unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [ "$MODE" = "global" ]; then
  CLAUDE_DIR="$(cd "$HOME" && pwd)/.claude"
else
  if [ ! -d "$TARGET_DIR" ]; then
    echo "target directory does not exist: $TARGET_DIR" >&2
    exit 1
  fi
  CLAUDE_DIR="$(cd "$TARGET_DIR" && pwd)/.claude"
fi

PIPELINE_DIR="$CLAUDE_DIR/spec-pipeline"
AGENTS_DIR="$CLAUDE_DIR/agents"
COMMANDS_DIR="$CLAUDE_DIR/commands"
SETTINGS_FILE="$CLAUDE_DIR/settings.json"

AGENT_FILES="extractor.md gap-analyzer.md contract-writer.md spec-writer.md"
COMMAND_FILES="spec-init.md spec-add.md spec-run.md spec-answer.md spec-status.md spec-export-issues.md spec-sync-issues.md"

echo "API Spec Pipeline uninstaller"
echo "  mode:        $MODE"
echo "  claude dir:  $CLAUDE_DIR"
[ "$DRY_RUN" = "1" ] && echo "  (dry run -- no files will be changed)"
echo

run() {
  echo "+ $*"
  [ "$DRY_RUN" = "1" ] || "$@"
}

if [ -d "$PIPELINE_DIR" ]; then
  run rm -rf "$PIPELINE_DIR"
else
  echo "(no spec-pipeline directory at $PIPELINE_DIR, skipping)"
fi

echo "-- removing installed agents --"
for name in $AGENT_FILES; do
  f="$AGENTS_DIR/$name"
  if [ -f "$f" ]; then
    run rm -f "$f"
  else
    echo "(not present: $f)"
  fi
done

echo "-- removing installed commands --"
for name in $COMMAND_FILES; do
  f="$COMMANDS_DIR/$name"
  if [ -f "$f" ]; then
    run rm -f "$f"
  else
    echo "(not present: $f)"
  fi
done

echo "-- removing our hook entry from settings.json (leaving everything else) --"
if [ -f "$SETTINGS_FILE" ]; then
  if [ "$DRY_RUN" != "1" ]; then
    python - "$SETTINGS_FILE" << 'PYEOF'
import json
import sys
from pathlib import Path

settings_path = Path(sys.argv[1])
settings = json.loads(settings_path.read_text(encoding="utf-8") or "{}")

hooks = settings.get("hooks", {})
post_tool_use = hooks.get("PostToolUse", [])

changed = False
new_post_tool_use = []
for entry in post_tool_use:
    kept_hooks = [
        h for h in entry.get("hooks", [])
        if "validate_story_write.sh" not in h.get("command", "")
    ]
    if len(kept_hooks) != len(entry.get("hooks", [])):
        changed = True
    if kept_hooks:
        entry["hooks"] = kept_hooks
        new_post_tool_use.append(entry)
    elif entry.get("hooks"):
        # entry had hooks but all were ours and got removed -- drop the whole entry
        pass
    else:
        new_post_tool_use.append(entry)

if changed:
    if new_post_tool_use:
        hooks["PostToolUse"] = new_post_tool_use
    else:
        hooks.pop("PostToolUse", None)
    if not hooks:
        settings.pop("hooks", None)
    settings_path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("removed spec-pipeline hook entry from settings.json")
else:
    print("no spec-pipeline hook entry found in settings.json")
PYEOF
  else
    echo "+ (dry run) would remove the validate_story_write.sh hook entry from $SETTINGS_FILE"
  fi
else
  echo "(no settings.json at $SETTINGS_FILE, skipping)"
fi

echo
echo "Done. Story workspaces (story-*-specs/) were not touched -- remove those"
echo "yourself if you no longer need that data."
