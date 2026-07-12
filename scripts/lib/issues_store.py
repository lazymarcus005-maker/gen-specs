"""Read/write .issues/issues-state.json and append to .issues/issues.log.jsonl.

This is the state layer for the Git Issue Export feature
(feature-work-git-issue.md section 4). It is COMPLETELY SEPARATE from the
original pipeline's .state/ store (lib/state_store.py): nothing here may
read or write .state/, and deleting the whole .issues/ directory must
leave the original pipeline fully functional.

State shape (feature-work-git-issue.md section 4.1):

{
  "storyId": "STORY-1234",
  "tracker": "github",
  "repo": "org/claims-service-repo",
  "specSha": "abc1234",
  "services": {
    "claims-service": {
      "status": "exported",            # not-exported | exported | out-of-sync | closed
      "scaffoldIssue": 41,
      "scaffoldSpecSha": "abc1234",
      "scaffoldBodyChecksum": "sha256:...",
      "apis": {
        "API-CLAIMS-SERVICE-001": {
          "issue": 42, "state": "open", "specSha": "abc1234",
          "bodyChecksum": "sha256:..."
        }
      }
    }
  }
}

Every external side effect (create/update/close/comment/label) MUST be
recorded via append_log with an explicit dryRun flag -- that log is the
audit trail required by feature-work-git-issue.md section 7.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ISSUES_DIR_NAME = ".issues"
STATE_FILE_NAME = "issues-state.json"
LOG_FILE_NAME = "issues.log.jsonl"

SERVICE_STATUSES = ("not-exported", "exported", "out-of-sync", "closed")


def issues_dir(story_root: Path) -> Path:
    return story_root / ISSUES_DIR_NAME


def state_file(story_root: Path) -> Path:
    return issues_dir(story_root) / STATE_FILE_NAME


def log_file(story_root: Path) -> Path:
    return issues_dir(story_root) / LOG_FILE_NAME


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def body_checksum(body: str) -> str:
    """Checksum of an issue body as last written by us. Used to detect
    user/agent edits on the tracker (divergence) before any overwrite."""
    return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


def init_state(story_id: str, tracker: str, repo: str, spec_sha: str) -> dict:
    return {
        "storyId": story_id,
        "tracker": tracker,
        "repo": repo,
        "specSha": spec_sha,
        "services": {},
    }


def has_state(story_root: Path) -> bool:
    return state_file(story_root).exists()


def load_state(story_root: Path) -> dict:
    with state_file(story_root).open("r", encoding="utf-8") as f:
        return json.load(f)


def save_state(story_root: Path, state: dict) -> None:
    validate_state(state)
    issues_dir(story_root).mkdir(parents=True, exist_ok=True)
    with state_file(story_root).open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
        f.write("\n")


def append_log(story_root: Path, record: dict) -> None:
    """record MUST contain: action, dryRun. Should contain issueNumber,
    apiId, specSha where applicable."""
    assert "action" in record and "dryRun" in record, "log record needs action + dryRun"
    issues_dir(story_root).mkdir(parents=True, exist_ok=True)
    entry = {"timestamp": now_iso(), **record}
    with log_file(story_root).open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def validate_state(state: dict) -> None:
    """Validate against schemas/issues-state.schema.json (same guarantee as
    the other pipeline artifacts). Raises jsonschema.ValidationError."""
    import jsonschema

    schema_path = Path(__file__).resolve().parent.parent.parent / "schemas" / "issues-state.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(state)


def service_entry(state: dict, service: str) -> dict:
    return state["services"].setdefault(service, {"status": "not-exported"})
