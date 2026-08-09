#!/usr/bin/env python3
"""Deterministic evaluator for the codegen acceptance test (DoD #12 of
rewrite-prompt.md).

Reads one API's `spec.md` from a story workspace, extracts its Acceptance
Criteria section, then keyword-matches each criterion against the contents of
every source file the codegen-worker wrote into a sandbox directory. Prints a
per-AC PASS/FAIL table and a final score. Always exits 0 -- the score is
informational; the command wrapper (spec-codegen-test.md) decides the pass
threshold, not this script.

Usage:
    python eval_codegen.py --story <story-dir> --api <apiId> --sandbox <dir>

Heuristics (mechanical, no LLM judgement -- mirrors the design of
readiness.py / check_links.py):
  * HTTP status mention (e.g. "200", "400", "404", "504") -> require the
    generated code to contain that status as a string or integer.
  * ALL_CAPS_UNDERSCORE error code -> require the code to reference that
    exact string.
  * Behavior verb (sort, filter, validate, return empty, etc.) -> require a
    related keyword from a small mapping dict.
  * A SPEC-GAP.md in the sandbox -> score 0 and report that the codegen
    refused due to missing info (this is a valid outcome, not a crash).

Score = (passed ACs / total ACs) * 100, rounded to an integer.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.spec_common import load_yaml  # noqa: E402

# Verb -> list of keywords (case-insensitive substring match). At least one
# hit in any generated file passes that clause of the AC.
BEHAVIOR_KEYWORDS: dict[str, list[str]] = {
    "sort": ["Sort", "OrderBy", "OrderByDescending", "sorted", "sort_by"],
    "filter": ["Where", "Filter", "filter", "ACTIVE", "status =="],
    "validate": ["Validator", "Validate", "Validation", "RuleFor", "Must"],
    "empty": ["Empty", "[]", "new List", "Array.Empty", "empty", "Count == 0"],
    "timeout": ["Timeout", "TimeSpan", "CancellationToken", "timeout"],
    "retry": ["Retry", "retry", "Polly"],
    "not found": ["NotFound", "404", "CUSTOMER_NOT_FOUND", "not found"],
    "descending": ["Descending", "OrderByDescending", "desc"],
    "ascending": ["Ascending", "OrderBy", "asc"],
    "map": ["Map", "Adapt", "ProjectTo", "mapper", "Mapster"],
    "auth": ["Auth", "Authorize", "Token", "auth"],
}

# File extensions we treat as generated code (anything else in the sandbox is
# ignored unless it's SPEC-GAP.md).
CODE_EXTENSIONS = {
    ".cs", ".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".java", ".kt",
    ".rs", ".rb", ".php", ".swift", ".scala",
}

# HTTP status codes we look for as bare 3-digit tokens in AC text.
HTTP_STATUS_RE = re.compile(r"\b([1-5][0-9]{2})\b")
# ALL_CAPS error codes: either multi-word with underscores (VALIDATION_ERROR,
# CUSTOMER_NOT_FOUND) or a single ALL_CAPS word of length >= 5 (TIMEOUT,
# ABORTED, FORBIDDEN). Length >= 5 avoids matching common acronyms in prose
# (API, HTTP, POST, GET, PUT, DELETE, ID, OK) that are not error codes.
ERROR_CODE_RE = re.compile(r"\b([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+|[A-Z][A-Z0-9]{4,})\b")
# AC line: "- AC-1 (REQ-...): ..." or "AC-1: ..." -- capture id + text.
AC_LINE_RE = re.compile(r"^\s*[-*]?\s*(AC-[0-9]+)\b[:\s].*$")


def parse_acceptance_criteria(spec_text: str) -> list[tuple[str, str]]:
    """Return [(ac_id, ac_text), ...] parsed from the Acceptance Criteria
    section of spec.md. Returns an empty list if the section is missing or
    contains no AC lines."""
    lines = spec_text.splitlines()
    in_section = False
    out: list[tuple[str, str]] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            # A heading. Detect entering the Acceptance Criteria section, and
            # leaving it (any other heading after we were in it).
            if "acceptance criteria" in stripped.lower():
                in_section = True
                continue
            if in_section:
                # We were in the AC section and hit a new heading -> done.
                break
            continue
        if not in_section:
            continue
        m = AC_LINE_RE.match(line)
        if m:
            ac_id = m.group(1)
            # Strip the leading "- AC-N" / "AC-N:" prefix from the text.
            text = re.sub(r"^\s*[-*]?\s*AC-[0-9]+\s*[:\-\s]*", "", line).strip()
            out.append((ac_id, text))
    return out


def read_all_code(sandbox: Path) -> str:
    """Concatenate every code file in the sandbox into one big string for
    keyword matching. Returns "" if no code files exist."""
    chunks: list[str] = []
    for p in sorted(sandbox.rglob("*")):
        if not p.is_file():
            continue
        if p.name == "SPEC-GAP.md":
            continue
        if p.suffix not in CODE_EXTENSIONS:
            continue
        try:
            chunks.append(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return "\n".join(chunks)


def has_spec_gap(sandbox: Path) -> bool:
    return (sandbox / "SPEC-GAP.md").is_file()


def evaluate_ac(ac_text: str, code: str) -> tuple[bool, str]:
    """Return (passed, reason). An AC passes only if EVERY clause extracted
    from its text is found in the code. Clauses: HTTP statuses, ALL_CAPS error
    codes, and behavior verbs (from BEHAVIOR_KEYWORDS). If no clauses are
    extractable at all, the AC FAILS with reason 'no extractable clauses' --
    we never give a free pass for an AC we couldn't parse."""
    clauses: list[tuple[str, str]] = []  # (kind, value)

    statuses = HTTP_STATUS_RE.findall(ac_text)
    for s in statuses:
        clauses.append(("http", s))

    error_codes = ERROR_CODE_RE.findall(ac_text)
    for ec in error_codes:
        clauses.append(("errorcode", ec))

    text_lower = ac_text.lower()
    for verb, keywords in BEHAVIOR_KEYWORDS.items():
        if verb in text_lower:
            clauses.append(("verb", verb))

    if not clauses:
        return False, "no extractable clauses"

    code_lower = code.lower()
    failures: list[str] = []
    for kind, value in clauses:
        if kind == "http":
            # Match the status as a standalone token (string "200" or int 200).
            if not re.search(rf"\b{re.escape(value)}\b", code):
                failures.append(f"http {value}")
        elif kind == "errorcode":
            if value not in code:
                failures.append(f"errorcode {value}")
        elif kind == "verb":
            keywords = BEHAVIOR_KEYWORDS[value]
            if not any(kw.lower() in code_lower for kw in keywords):
                failures.append(f"verb {value}")

    if failures:
        return False, "; ".join(failures)
    return True, "ok"


def truncate(text: str, width: int = 60) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= width else text[: width - 1] + "\u2026"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--story", required=True, help="story workspace dir")
    parser.add_argument("--api", required=True, help="apiId to evaluate")
    parser.add_argument("--sandbox", required=True, help="sandbox dir with generated code")
    args = parser.parse_args()

    story = Path(args.story).resolve()
    sandbox = Path(args.sandbox).resolve()

    if not story.is_dir():
        print(f"ERROR: story dir not found: {story}", file=sys.stderr)
        return 0
    if not sandbox.is_dir():
        print(f"ERROR: sandbox dir not found: {sandbox}", file=sys.stderr)
        return 0

    # Locate the API's spec.md via manifest.yml -> services[].apis[].path.
    manifest_path = story / "manifest.yml"
    if not manifest_path.is_file():
        print(f"ERROR: manifest.yml not found in {story}", file=sys.stderr)
        return 0
    manifest = load_yaml(manifest_path)
    codegen_rel: str | None = None
    for svc in manifest.get("services", []) or []:
        for api in svc.get("apis", []) or []:
            if api.get("id") == args.api:
                codegen_rel = api.get("path")
                break
        if codegen_rel:
            break
    if not codegen_rel:
        print(f"ERROR: apiId {args.api!r} not found in manifest.yml", file=sys.stderr)
        return 0

    codegen_path = (story / codegen_rel).resolve()
    api_dir = codegen_path.parent
    spec_path = api_dir / "spec.md"
    if not spec_path.is_file():
        print(f"ERROR: spec.md not found at {spec_path}", file=sys.stderr)
        return 0

    spec_text = spec_path.read_text(encoding="utf-8")
    acs = parse_acceptance_criteria(spec_text)
    if not acs:
        print(f"ERROR: no acceptance criteria parsed from {spec_path}", file=sys.stderr)
        return 0

    # SPEC-GAP short-circuit: the worker refused to generate code.
    if has_spec_gap(sandbox):
        gap_text = (sandbox / "SPEC-GAP.md").read_text(encoding="utf-8", errors="replace")
        print("SPEC-GAP detected: codegen refused due to missing info.")
        print("--- SPEC-GAP.md ---")
        print(gap_text)
        print("--------------------")
        for ac_id, ac_text in acs:
            print(f"{ac_id:8s} | {truncate(ac_text):60s} | FAIL (spec-gap)")
        score = 0
        print(f"\nScore: {score}% (spec-gap: codegen refused, no code to evaluate)")
        return 0

    code = read_all_code(sandbox)
    if not code.strip():
        print("WARNING: no generated code files found in sandbox; all ACs will FAIL.")

    passed = 0
    print(f"{'AC':8s} | {'Criterion':60s} | Result")
    print("-" * 80)
    for ac_id, ac_text in acs:
        ok, reason = evaluate_ac(ac_text, code)
        status = "PASS" if ok else "FAIL"
        if ok:
            passed += 1
        detail = "" if ok else f"  ({reason})"
        print(f"{ac_id:8s} | {truncate(ac_text):60s} | {status}{detail}")

    total = len(acs)
    score = round((passed / total) * 100) if total else 0
    print("-" * 80)
    print(f"Score: {score}% ({passed}/{total} acceptance criteria passed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())