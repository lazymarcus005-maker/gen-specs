#!/usr/bin/env bash
# PostToolUse hook for Write|Edit.
#
# Fires on every Write/Edit, but only acts when the touched file lives
# inside a story-*-specs/ workspace (see rewrite-prompt.md section 4).
# When it does, it runs validate_schema.py + check_budget.py against that
# story and blocks the turn (decision:block) if either fails -- this is
# the enforcement mechanism for "deterministic template" from
# HANDOFF.md section 3, not just a prompt-level request.
#
# Uses python (not jq) for JSON in/out -- jq is not guaranteed present.
#
# ROOT is derived from this script's own location (not hardcoded), so the
# same script works no matter which project it's installed into -- see
# install.sh, which copies scripts/ verbatim into the target project root.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PY="python"

INPUT="$(cat)"

FILE_PATH="$(printf '%s' "$INPUT" | "$PY" -c '
import json, sys
try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)
path = (data.get("tool_input") or {}).get("file_path") or (data.get("tool_response") or {}).get("filePath") or ""
print(path)
')"

if [ -z "$FILE_PATH" ]; then
  exit 0
fi

NORM_PATH="${FILE_PATH//\\//}"

if [[ "$NORM_PATH" != *"story-"*"-specs"* ]]; then
  exit 0
fi

STORY_ROOT="$(printf '%s\n' "$NORM_PATH" | awk -F/ '{
  out = "";
  for (i = 1; i <= NF; i++) {
    out = (out == "" ? $i : out "/" $i);
    if ($i ~ /^story-.*-specs$/) { print out; exit }
  }
}')"

if [ -z "$STORY_ROOT" ]; then
  exit 0
fi

SCHEMA_OUT="$("$PY" "$ROOT/scripts/validate_schema.py" --story "$STORY_ROOT" 2>&1)"
SCHEMA_STATUS=$?

BUDGET_OUT="$("$PY" "$ROOT/scripts/check_budget.py" --story "$STORY_ROOT" 2>&1)"
BUDGET_STATUS=$?

if [ "$SCHEMA_STATUS" -ne 0 ] || [ "$BUDGET_STATUS" -ne 0 ]; then
  REASON="Spec artifact validation failed for $STORY_ROOT

--- validate_schema.py ---
$SCHEMA_OUT

--- check_budget.py ---
$BUDGET_OUT"
  "$PY" -c '
import json, sys
print(json.dumps({"decision": "block", "reason": sys.argv[1]}))
' "$REASON"
  exit 0
fi

exit 0
