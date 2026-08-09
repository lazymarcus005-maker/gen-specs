#!/usr/bin/env bash
# Install the API Spec Pipeline (agents, commands, scripts, schemas, hook)
# into a target project's .claude/ directory, or globally into ~/.claude/.
#
# Usage:
#   ./install.sh                     # install into the current directory (workspace mode)
#   ./install.sh --target /path/to/project
#   ./install.sh --global            # install into ~/.claude (available in every project)
#   ./install.sh --dry-run           # show what would happen, change nothing
#
# Everything is copied under <claude-dir>/spec-pipeline/{scripts,schemas} --
# never into a bare top-level scripts/ or schemas/ folder in the target
# project -- so install/uninstall can never collide with or delete a
# target project's own scripts/schemas directories. Agents and commands
# go into <claude-dir>/agents and <claude-dir>/commands with their
# `scripts/...` / `schemas/...` references rewritten to point at the
# installed spec-pipeline location.
#
# Re-running install is idempotent: files are overwritten with the current
# version, and the settings.json hook entry is only added once.
set -euo pipefail

SOURCE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE="workspace"
TARGET_DIR="."
DRY_RUN=0

while [ $# -gt 0 ]; do
  case "$1" in
    --global) MODE="global"; shift ;;
    --target) TARGET_DIR="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help)
      sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *) echo "unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [ "$MODE" = "global" ]; then
  # Normalize to forward slashes -- on Windows $HOME can be backslash-style
  # depending on how the shell was launched, and a mixed-separator path
  # baked into installed .md files is needlessly fragile downstream.
  CLAUDE_DIR="$(cd "$HOME" && pwd)/.claude"
else
  CLAUDE_DIR="$(cd "$TARGET_DIR" && pwd)/.claude"
fi

PIPELINE_DIR="$CLAUDE_DIR/spec-pipeline"
AGENTS_DIR="$CLAUDE_DIR/agents"
COMMANDS_DIR="$CLAUDE_DIR/commands"
SETTINGS_FILE="$CLAUDE_DIR/settings.json"

# Path prefix baked into the copied .md files' `scripts/...` / `schemas/...`
# references. Global installs use an absolute path since commands run with
# cwd = whatever project the user is in, not ~/.claude.
if [ "$MODE" = "global" ]; then
  REF_PREFIX="$PIPELINE_DIR/"
  HOOK_COMMAND="bash \"$PIPELINE_DIR/scripts/hooks/validate_story_write.sh\""
else
  REF_PREFIX=".claude/spec-pipeline/"
  HOOK_COMMAND="bash .claude/spec-pipeline/scripts/hooks/validate_story_write.sh"
fi

echo "API Spec Pipeline installer"
echo "  mode:          $MODE"
echo "  claude dir:    $CLAUDE_DIR"
echo "  pipeline dir:  $PIPELINE_DIR"
[ "$DRY_RUN" = "1" ] && echo "  (dry run -- no files will be changed)"
echo

run() {
  echo "+ $*"
  [ "$DRY_RUN" = "1" ] || "$@"
}

run mkdir -p "$PIPELINE_DIR" "$AGENTS_DIR" "$COMMANDS_DIR"

# Optional: if the user has Ollama installed, hint at how to use Qwen 3.6 35B Q4
# with this pipeline. Ollama is NOT a prerequisite -- this is informational only.
if command -v ollama >/dev/null 2>&1; then
  echo "-- Ollama detected --"
  echo "    To use Qwen 3.6 35B Q4 with this pipeline:"
  echo "      ollama pull qwen3.6:35b-q4"
  echo "    then copy model-profile.example.yml to model-profile.yml and set"
  echo "    MODEL_PROFILE=qwen-35b-q4. See HOW-TO-USE.md section"
  echo "    'การใช้งานกับ Qwen / Ollama'."
  echo
fi

echo "-- copying scripts/ and schemas/ --"
# rm the destination first -- `cp -r src dst` nests src inside an existing
# dst directory instead of overwriting it, which silently doubles up
# (scripts/scripts/...) on every re-install otherwise.
run rm -rf "$PIPELINE_DIR/scripts" "$PIPELINE_DIR/schemas"
run cp -r "$SOURCE_ROOT/scripts" "$PIPELINE_DIR/scripts"
run cp -r "$SOURCE_ROOT/schemas" "$PIPELINE_DIR/schemas"
if [ "$DRY_RUN" != "1" ]; then
  find "$PIPELINE_DIR/scripts" -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
fi

echo "-- copying model-profile.example.yml --"
run cp "$SOURCE_ROOT/model-profile.example.yml" "$PIPELINE_DIR/model-profile.example.yml"

# Rewriting is done with Python's literal str.replace, not sed -- sed
# treats backslashes in the replacement string as escape directives (\U,
# \1, etc.), which silently corrupts Windows-style paths in REF_PREFIX
# (e.g. "C:\Users\..." loses characters). str.replace has no such
# gotcha for arbitrary literal text.
rewrite_and_copy() {
  local src="$1" dst="$2"
  python3 - "$src" "$dst" "$REF_PREFIX" << 'PYEOF'
import sys
src, dst, prefix = sys.argv[1], sys.argv[2], sys.argv[3]
text = open(src, encoding="utf-8").read()
text = text.replace("scripts/", prefix + "scripts/").replace("schemas/", prefix + "schemas/")
open(dst, "w", encoding="utf-8").write(text)
PYEOF
}

echo "-- copying agents (with path references rewritten) --"
for f in "$SOURCE_ROOT/.claude/agents/"*.md; do
  name="$(basename "$f")"
  echo "+ install agent: $name"
  [ "$DRY_RUN" != "1" ] && rewrite_and_copy "$f" "$AGENTS_DIR/$name"
done

echo "-- copying commands (with path references rewritten) --"
for f in "$SOURCE_ROOT/.claude/commands/"*.md; do
  name="$(basename "$f")"
  echo "+ install command: $name"
  [ "$DRY_RUN" != "1" ] && rewrite_and_copy "$f" "$COMMANDS_DIR/$name"
done

echo "-- merging PostToolUse hook into settings.json --"
if [ "$DRY_RUN" != "1" ]; then
  python3 - "$SETTINGS_FILE" "$HOOK_COMMAND" << 'PYEOF'
import json
import sys
from pathlib import Path

settings_path = Path(sys.argv[1])
hook_command = sys.argv[2]

settings = {}
if settings_path.exists():
    settings = json.loads(settings_path.read_text(encoding="utf-8") or "{}")

hooks = settings.setdefault("hooks", {})
post_tool_use = hooks.setdefault("PostToolUse", [])

already_installed = any(
    h.get("command", "").find("validate_story_write.sh") != -1
    for entry in post_tool_use
    for h in entry.get("hooks", [])
)

if not already_installed:
    post_tool_use.append({
        "matcher": "Write|Edit",
        "hooks": [
            {
                "type": "command",
                "command": hook_command,
                "timeout": 30,
                "statusMessage": "Validating spec artifact (schema + budget)...",
            }
        ],
    })
    print(f"added hook entry: {hook_command}")
else:
    print("hook already present, left untouched (idempotent reinstall)")

settings_path.parent.mkdir(parents=True, exist_ok=True)
settings_path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
PYEOF
else
  echo "+ (dry run) would merge hook command into $SETTINGS_FILE: $HOOK_COMMAND"
fi

echo
echo "Done."
if [ "$MODE" = "global" ]; then
  echo "Installed globally -- /spec-init, /spec-add, /spec-run, /spec-answer, /spec-status,"
  echo "/spec-export-issues, /spec-sync-issues"
  echo "are now available in every project you open with Claude Code."
else
  echo "Installed into: $(cd "$TARGET_DIR" && pwd)"
  echo "Run the commands from that project's Claude Code session."
fi
echo
echo "IMPORTANT: newly installed agents and hooks are not picked up until you"
echo "open the /hooks menu once (reloads config) or restart the session --"
echo "this is a Claude Code config-watcher limitation, not an install failure."
