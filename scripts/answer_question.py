#!/usr/bin/env python3
"""Record a decision answering an open question, and propagate invalidation.

Per rewrite-prompt.md sections 5.2/5.3/9: answering a question is not just
filling in `answer` -- it must (a) create a traceable decision, (b) figure
out which already-generated artifacts that decision makes stale, (c) mark
those artifacts invalidated in state, and (d) reopen any pipeline stage
that had already produced them, so /spec-run knows to redo only that work
-- never a full regeneration (rewrite-prompt.md section 11 restrictions).

Usage:
    python answer_question.py --story <dir> --question Q-001 \\
        --decision "Return HTTP 200 with an empty items array" \\
        --answered-by user [--option A]

Exit code 0 on success. Exit code 1 if the question doesn't exist or is
already answered (re-answering requires a human decision, not a silent
overwrite -- see rewrite-prompt.md section 11: "ห้าม model แก้ confirmed
decision เอง").
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import state_store as ss  # noqa: E402
from lib.spec_common import load_yaml, rel  # noqa: E402
import yaml  # noqa: E402


def load_list(path: Path) -> list:
    return load_yaml(path) or [] if path.exists() else []


def save_list(path: Path, data: list) -> None:
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def next_decision_id(decisions: list[dict]) -> str:
    max_n = 0
    for d in decisions:
        m = re.match(r"DEC-(\d+)", d.get("id", ""))
        if m:
            max_n = max(max_n, int(m.group(1)))
    return f"DEC-{max_n + 1:03d}"


def find_affected_artifacts(story_root: Path, question: dict) -> list[str]:
    """Resolve a question's `affects` list (REQ ids and/or path fragments)
    to real artifact files that currently exist on disk. At early pipeline
    stages (before any API has been generated) this is usually empty --
    that's correct, there's nothing to invalidate yet."""
    affects = question.get("affects", [])
    req_ids = {a for a in affects if re.match(r"^REQ-[0-9]{3,}$", a)}
    path_fragments = [a for a in affects if a not in req_ids]

    artifacts: set[str] = set()

    # Path-fragment affects: resolve any spec.md/mapping.md/codegen.yml under it.
    for frag in path_fragments:
        base = (story_root / frag).resolve()
        if base.is_dir():
            for name in ("spec.md", "mapping.md", "codegen.yml"):
                f = base / name
                if f.exists():
                    artifacts.add(rel(f, story_root))

    # REQ-id affects: find every generated API whose codegen.yml references it.
    if req_ids:
        for codegen_file in story_root.rglob("codegen.yml"):
            data = load_yaml(codegen_file) or {}
            refs = set(data.get("requirementRefs", []))
            if not (refs & req_ids):
                continue
            api_dir = codegen_file.parent
            for name in ("spec.md", "mapping.md", "codegen.yml"):
                f = api_dir / name
                if f.exists():
                    artifacts.add(rel(f, story_root))
            service_contract = api_dir.parent.parent / "contract.openapi.yml"
            if service_contract.exists():
                artifacts.add(rel(service_contract, story_root))

    return sorted(artifacts)


def promote_resolved_requirements(story_root: Path, question: dict, decision_id: str) -> list[str]:
    """A decision that answers a question resolves the ambiguity around any
    REQ directly named in that question's `affects` list. Promote those
    requirements from needs-confirmation/conflicted to confirmed -- this is
    what makes readiness.py's requirementCoverage gate meaningful instead
    of depending on a status nothing ever sets. Requirements not directly
    named (e.g. only referenced via a path fragment) are left untouched;
    only an explicit REQ- id in `affects` counts as "this decision is about
    that requirement", not an inference."""
    req_ids = {a for a in question.get("affects", []) if re.match(r"^REQ-[0-9]{3,}$", a)}
    if not req_ids:
        return []

    requirements_path = story_root / "requirements.yml"
    requirements = load_list(requirements_path)
    promoted = []
    for r in requirements:
        if r["id"] in req_ids and r.get("status") in ("needs-confirmation", "conflicted"):
            r["status"] = "confirmed"
            note = f"resolved by {decision_id}"
            r["notes"] = f"{r['notes']}; {note}".strip("; ") if r.get("notes") else note
            promoted.append(r["id"])
    if promoted:
        save_list(requirements_path, requirements)
    return promoted


def answer_question(
    story_root: Path,
    question_id: str,
    decision_text: str,
    answered_by: str,
    option_id: str | None,
) -> dict:
    questions_path = story_root / "questions.yml"
    questions = load_list(questions_path)
    question = next((q for q in questions if q["id"] == question_id), None)
    if question is None:
        raise KeyError(f"question not found: {question_id}")
    if question["status"] == "answered":
        raise ValueError(
            f"{question_id} is already answered (answer={question['answer']!r}) -- "
            f"re-answering a confirmed decision requires deliberate human action, "
            f"not a silent overwrite"
        )

    artifacts = find_affected_artifacts(story_root, question)

    decisions_path = story_root / "decisions.yml"
    decisions = load_list(decisions_path)
    dec_id = next_decision_id(decisions)
    decision_entry = {
        "id": dec_id,
        "questionId": question_id,
        "decision": decision_text,
        "answeredBy": answered_by,
        "answeredAt": ss.now_iso(),
        "invalidates": artifacts,
    }
    decisions.append(decision_entry)
    save_list(decisions_path, decisions)

    question["status"] = "answered"
    question["answer"] = option_id if option_id else decision_text
    save_list(questions_path, questions)

    promoted = promote_resolved_requirements(story_root, question, dec_id)

    ss.append_log(
        story_root,
        {"event": "question-answered", "questionId": question_id, "decisionId": dec_id, "promotedRequirements": promoted},
    )

    if artifacts:
        ss.invalidate_artifacts(story_root, artifacts)
        for stage in ("generate", "validate"):
            ss.reopen_stage(story_root, stage)

    remaining_blocking = [
        q["id"] for q in questions
        if q.get("priority") == "blocking" and q.get("status") == "open"
    ]
    ss.set_blocking_questions(story_root, remaining_blocking)

    return decision_entry, promoted


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--story", required=True, type=Path)
    parser.add_argument("--question", required=True)
    parser.add_argument("--decision", required=True, help="the decision text, recorded verbatim in decisions.yml")
    parser.add_argument("--answered-by", default="user")
    parser.add_argument("--option", default=None, help="option id (e.g. A) if the question had options")
    args = parser.parse_args()

    story_root = args.story.resolve()
    if not story_root.is_dir():
        parser.error(f"not a directory: {story_root}")

    try:
        decision_entry, promoted = answer_question(story_root, args.question, args.decision, args.answered_by, args.option)
    except (KeyError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    print(f"recorded {decision_entry['id']} for {args.question}")
    if decision_entry["invalidates"]:
        print("invalidated artifacts (will be regenerated on next /spec-run):")
        for a in decision_entry["invalidates"]:
            print(f"  - {a}")
    else:
        print("no existing artifacts affected (nothing generated yet for this requirement)")
    if promoted:
        print(f"promoted to confirmed: {', '.join(promoted)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
