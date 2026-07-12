"""Read/write .state/state.json and append to .state/state.log.jsonl.

State shape (rewrite-prompt.md section 9):

{
  "storyId": "STORY-1234",
  "revision": 7,
  "currentStage": "analyze",
  "status": "in-progress",           # in-progress | waiting-for-user | blocked | completed
  "stages": {
    "ingest":   {"status": "passed", "attempt": 1},
    ...
  },
  "blockingQuestions": ["Q-002"],
  "invalidatedArtifacts": []
}

Stage status: pending | in-progress | passed | failed
This module is used by plain CLI scripts run via Bash (init_story.py,
state.py, spec-run's orchestration) -- NOT by the Workflow tool's JS
runtime -- so real timestamps (datetime.utcnow) are fine here.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STAGES = ["ingest", "extract", "analyze", "answer", "generate", "validate"]

STATE_DIR_NAME = ".state"
STATE_FILE_NAME = "state.json"
LOG_FILE_NAME = "state.log.jsonl"


def state_dir(story_root: Path) -> Path:
    return story_root / STATE_DIR_NAME


def state_file(story_root: Path) -> Path:
    return state_dir(story_root) / STATE_FILE_NAME


def log_file(story_root: Path) -> Path:
    return state_dir(story_root) / LOG_FILE_NAME


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_state(story_id: str) -> dict:
    return {
        "storyId": story_id,
        "revision": 0,
        "currentStage": STAGES[0],
        "status": "in-progress",
        "stages": {stage: {"status": "pending", "attempt": 0} for stage in STAGES},
        "blockingQuestions": [],
        "invalidatedArtifacts": [],
    }


def load_state(story_root: Path) -> dict:
    with state_file(story_root).open("r", encoding="utf-8") as f:
        return json.load(f)


def save_state(story_root: Path, state: dict) -> None:
    state_dir(story_root).mkdir(parents=True, exist_ok=True)
    with state_file(story_root).open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
        f.write("\n")


def append_log(story_root: Path, record: dict) -> None:
    state_dir(story_root).mkdir(parents=True, exist_ok=True)
    entry = {"timestamp": now_iso(), **record}
    with log_file(story_root).open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def next_stage(state: dict) -> str | None:
    """First stage that has not passed, in pipeline order. None if all passed."""
    for stage in STAGES:
        if state["stages"].get(stage, {}).get("status") != "passed":
            return stage
    return None


def start_stage(story_root: Path, stage: str) -> dict:
    state = load_state(story_root)
    entry = state["stages"].setdefault(stage, {"status": "pending", "attempt": 0})
    entry["attempt"] += 1
    entry["status"] = "in-progress"
    state["currentStage"] = stage
    save_state(story_root, state)
    append_log(story_root, {"event": "stage-start", "stage": stage, "attempt": entry["attempt"]})
    return state


def finish_stage(
    story_root: Path,
    stage: str,
    status: str,
    *,
    changed_artifacts: list[str] | None = None,
    error: str | None = None,
    model: str | None = None,
    token_usage: dict | None = None,
    duration_seconds: float | None = None,
) -> dict:
    assert status in ("passed", "failed")
    state = load_state(story_root)
    entry = state["stages"].setdefault(stage, {"status": "pending", "attempt": 0})
    entry["status"] = status
    state["revision"] += 1

    if status == "failed":
        state["status"] = "blocked"
    else:
        upcoming = next_stage(state)
        state["status"] = "completed" if upcoming is None else "in-progress"
        state["currentStage"] = upcoming or stage

    save_state(story_root, state)
    append_log(
        story_root,
        {
            "event": "stage-finish",
            "stage": stage,
            "status": status,
            "revision": state["revision"],
            "changedArtifacts": changed_artifacts or [],
            "error": error,
            "model": model,
            "tokenUsage": token_usage,
            "durationSeconds": duration_seconds,
        },
    )
    return state


def set_blocking_questions(story_root: Path, question_ids: list[str]) -> dict:
    state = load_state(story_root)
    state["blockingQuestions"] = sorted(set(question_ids))
    if state["blockingQuestions"]:
        state["status"] = "waiting-for-user"
    elif state["status"] == "waiting-for-user":
        # last blocking question just cleared -- pipeline can proceed again.
        # Don't touch "blocked" (stage failure) or "completed", only the
        # waiting-for-user condition this function itself is responsible for.
        state["status"] = "in-progress"
    save_state(story_root, state)
    append_log(story_root, {"event": "blocking-questions-set", "questionIds": state["blockingQuestions"]})
    return state


def reopen_stage(story_root: Path, stage: str) -> dict:
    """Reset a previously-passed stage back to pending because a decision
    invalidated artifacts it produced. Does not touch stages that have not
    run yet, and does not reset the attempt counter (history is kept)."""
    assert stage in STAGES
    state = load_state(story_root)
    entry = state["stages"].setdefault(stage, {"status": "pending", "attempt": 0})
    if entry["status"] != "passed":
        return state  # nothing to reopen -- it never passed, or is already pending/failed
    entry["status"] = "pending"
    state["currentStage"] = next_stage(state) or stage
    if not state["blockingQuestions"]:
        state["status"] = "in-progress"
    save_state(story_root, state)
    append_log(story_root, {"event": "stage-reopened", "stage": stage})
    return state


def invalidate_artifacts(story_root: Path, artifact_paths: list[str]) -> dict:
    state = load_state(story_root)
    existing = set(state.get("invalidatedArtifacts", []))
    existing.update(artifact_paths)
    state["invalidatedArtifacts"] = sorted(existing)
    save_state(story_root, state)
    append_log(story_root, {"event": "artifacts-invalidated", "artifacts": artifact_paths})
    return state


def clear_invalidated(story_root: Path, artifact_paths: list[str]) -> dict:
    state = load_state(story_root)
    remaining = set(state.get("invalidatedArtifacts", [])) - set(artifact_paths)
    state["invalidatedArtifacts"] = sorted(remaining)
    save_state(story_root, state)
    return state
