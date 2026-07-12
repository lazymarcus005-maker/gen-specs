#!/usr/bin/env python3
"""Cross-reference and link integrity checks for a story workspace.

Mechanical checks only (no LLM judgement) -- per rewrite-prompt.md section 8:

  * every REQ-/DEC-/Q-/DIA-/SRC- id referenced anywhere resolves to a real
    entry in its registry file (requirements.yml / decisions.yml /
    questions.yml / diagrams/*.mmd / sources.yml)
  * every relative markdown link `[label](path)` resolves to a file that
    exists on disk
  * every diagram under diagrams/ is linked from at least one other file
    (no orphan diagrams)
  * every operationId referenced from gateway-spec.md resolves to an
    operationId that actually exists in some services/*/contract.openapi.yml

Usage:
    python check_links.py --story <story-dir>

Exit code 0 = no violations. Exit code 1 = at least one violation.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.spec_common import ID_PATTERNS, extract_ids, iter_artifact_files, load_yaml, rel  # noqa: E402

MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
OPERATION_ID_RE = re.compile(r"operationId:\s*([A-Za-z0-9_]+)")


def collect_registries(story_root: Path) -> dict:
    reg = {"REQ": set(), "DEC": set(), "Q": set(), "SRC": set(), "DIA": set()}

    req_file = story_root / "requirements.yml"
    if req_file.exists():
        for item in load_yaml(req_file) or []:
            reg["REQ"].add(item["id"])

    dec_file = story_root / "decisions.yml"
    if dec_file.exists():
        for item in load_yaml(dec_file) or []:
            reg["DEC"].add(item["id"])

    q_file = story_root / "questions.yml"
    if q_file.exists():
        for item in load_yaml(q_file) or []:
            reg["Q"].add(item["id"])

    src_file = story_root / "sources.yml"
    if src_file.exists():
        for item in load_yaml(src_file) or []:
            reg["SRC"].add(item["id"])

    diagrams_dir = story_root / "diagrams"
    if diagrams_dir.exists():
        for f in diagrams_dir.glob("DIA-*.mmd"):
            m = re.match(r"(DIA-[0-9]{3,})", f.stem)
            if m:
                reg["DIA"].add(m.group(1))

    return reg


def collect_operation_ids(story_root: Path) -> dict[str, str]:
    """operationId -> relative path of the contract file that defines it."""
    op_ids: dict[str, str] = {}
    for contract in story_root.rglob("*.openapi.yml"):
        try:
            data = load_yaml(contract)
        except Exception:  # noqa: BLE001
            continue
        paths = (data or {}).get("paths", {}) or {}
        for _route, methods in paths.items():
            if not isinstance(methods, dict):
                continue
            for _method, op in methods.items():
                if isinstance(op, dict) and "operationId" in op:
                    op_ids[op["operationId"]] = rel(contract, story_root)
    return op_ids


def check_id_references(story_root: Path, reg: dict) -> list[str]:
    errors = []
    for path in iter_artifact_files(story_root):
        text = path.read_text(encoding="utf-8", errors="replace")
        for prefix in ("REQ", "DEC", "Q", "DIA", "SRC"):
            for found_id in extract_ids(text, prefix):
                if found_id not in reg[prefix]:
                    errors.append(f"{rel(path, story_root)}: references unknown {found_id}")
    return errors


def check_markdown_links(story_root: Path) -> list[str]:
    errors = []
    for path in iter_artifact_files(story_root):
        if path.suffix != ".md":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for target in MD_LINK_RE.findall(text):
            target = target.split("#", 1)[0].strip()
            if not target or target.startswith(("http://", "https://", "mailto:")):
                continue
            resolved = (path.parent / target).resolve()
            if not resolved.exists():
                errors.append(f"{rel(path, story_root)}: broken link -> {target}")
    return errors


def check_orphan_diagrams(story_root: Path) -> list[str]:
    diagrams_dir = story_root / "diagrams"
    if not diagrams_dir.exists():
        return []
    diagram_files = sorted(diagrams_dir.glob("*.mmd"))
    if not diagram_files:
        return []

    referenced: set[str] = set()
    for path in iter_artifact_files(story_root):
        if path.suffix == ".mmd":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for target in MD_LINK_RE.findall(text):
            target = target.split("#", 1)[0].strip()
            referenced.add(Path(target).name)
        # also catch bare-path references in YAML (e.g. impactDiagram: diagrams/DIA-001-...)
        for m in re.finditer(r"diagrams/([A-Za-z0-9_.\-]+\.mmd)", text):
            referenced.add(m.group(1))

    errors = []
    for f in diagram_files:
        if f.name not in referenced:
            errors.append(f"diagrams/{f.name}: orphan diagram, not linked from any file")
    return errors


def check_gateway_routes(story_root: Path, op_ids: dict[str, str]) -> list[str]:
    gateway_spec = story_root / "gateway" / "gateway-spec.md"
    if not gateway_spec.exists():
        return []
    text = gateway_spec.read_text(encoding="utf-8", errors="replace")
    referenced_ops = set(OPERATION_ID_RE.findall(text))
    errors = []
    for op in referenced_ops:
        if op not in op_ids:
            errors.append(
                f"gateway/gateway-spec.md: references operationId {op} which does not exist "
                f"in any services/*/contract.openapi.yml"
            )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--story", required=True, type=Path)
    args = parser.parse_args()

    story_root = args.story.resolve()
    if not story_root.is_dir():
        parser.error(f"not a directory: {story_root}")

    reg = collect_registries(story_root)
    op_ids = collect_operation_ids(story_root)

    errors: list[str] = []
    errors.extend(check_id_references(story_root, reg))
    errors.extend(check_markdown_links(story_root))
    errors.extend(check_orphan_diagrams(story_root))
    errors.extend(check_gateway_routes(story_root, op_ids))

    if errors:
        for line in sorted(set(errors)):
            print(line)
        print(f"\nFAILED: {len(set(errors))} link violation(s)")
        return 1

    print("OK: all cross-references and links resolve")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
