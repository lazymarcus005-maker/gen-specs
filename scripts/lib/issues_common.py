"""Shared helpers for export_issues.py / sync_issues.py: git plumbing and
deterministic issue body templates (feature-work-git-issue.md section 3).

Everything here is pure-mechanical -- no LLM, no tracker calls. Bodies are
rendered from manifest.yml + codegen.yml data only, and must always end
with the spec-issue-meta line (the machine-readable Issue <-> API key).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from .issue_tracker import render_meta
from .spec_common import load_yaml

SCAFFOLD_API_ID_PREFIX = "scaffold:"


class GitError(Exception):
    pass


# ---------------------------------------------------------------------------
# git plumbing
# ---------------------------------------------------------------------------

def run_git(repo_root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True, text=True, encoding="utf-8",
    )
    if proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def find_repo_root(start: Path) -> Path:
    out = run_git(start if start.is_dir() else start.parent, "rev-parse", "--show-toplevel")
    return Path(out.strip())


def head_sha(repo_root: Path) -> str:
    return run_git(repo_root, "rev-parse", "HEAD").strip()


def story_rel(repo_root: Path, story_root: Path) -> str:
    return story_root.resolve().relative_to(repo_root.resolve()).as_posix()


def dirty_spec_paths(repo_root: Path, story_root: Path) -> list[str]:
    """Uncommitted changes inside the story workspace, EXCLUDING the two
    pipeline-local state dirs (.state/, .issues/) which are never part of
    the spec content a SHA pins."""
    rel = story_rel(repo_root, story_root)
    out = run_git(repo_root, "status", "--porcelain", "--", rel)
    dirty = []
    for line in out.splitlines():
        path = line[3:].strip().strip('"')
        norm = path.replace("\\", "/")
        if f"{rel}/.state/" in norm or f"{rel}/.issues/" in norm:
            continue
        dirty.append(norm)
    return dirty


def changed_files_between(repo_root: Path, old_sha: str, new_sha: str, story_root: Path) -> set[str]:
    rel = story_rel(repo_root, story_root)
    out = run_git(repo_root, "diff", "--name-only", old_sha, new_sha, "--", rel)
    return {line.strip().replace("\\", "/") for line in out.splitlines() if line.strip()}


# ---------------------------------------------------------------------------
# readOrder resolution
# ---------------------------------------------------------------------------

def read_order_repo_paths(repo_root: Path, story_root: Path, codegen_path: Path) -> list[str]:
    """codegen.yml itself + every readOrder entry, as repo-relative posix
    paths. This is the exact file set a per-API issue points at -- sync
    treats the API as affected iff one of these changed."""
    codegen = load_yaml(codegen_path) or {}
    api_dir = codegen_path.parent
    paths = [codegen_path]
    for entry in codegen.get("readOrder", []):
        paths.append((api_dir / entry).resolve())
    result = []
    for p in paths:
        try:
            result.append(Path(p).resolve().relative_to(repo_root.resolve()).as_posix())
        except ValueError:
            continue  # outside the repo -- cannot be pinned, skip
    return result


def scaffold_watch_paths(repo_root: Path, story_root: Path, service: str, manifest: dict) -> list[str]:
    """Files the scaffold issue depends on: every codegen.yml of the
    service (shared interfaces come from their `dependencies` blocks)."""
    paths = []
    for svc in manifest.get("services", []):
        if svc["id"] != service:
            continue
        for api in svc.get("apis", []):
            codegen_path = (story_root / api["path"]).resolve()
            try:
                paths.append(codegen_path.relative_to(repo_root.resolve()).as_posix())
            except ValueError:
                continue
    return paths


# ---------------------------------------------------------------------------
# titles / labels / bodies (deterministic templates)
# ---------------------------------------------------------------------------

def scaffold_api_id(service: str) -> str:
    return f"{SCAFFOLD_API_ID_PREFIX}{service}"


def scaffold_title(service: str) -> str:
    return f"[scaffold] {service}: project scaffold + shared dependencies"


def api_title(api_id: str, operation_id: str) -> str:
    return f"[api] {api_id}: {operation_id}"


def scaffold_labels(service: str) -> list[str]:
    return ["spec-gen", f"service:{service}", "type:scaffold"]


def api_labels(service: str, api_id: str) -> list[str]:
    return ["spec-gen", f"service:{service}", f"apiId:{api_id}", "type:api"]


def rework_labels(service: str, api_id: str) -> list[str]:
    return ["spec-gen", f"service:{service}", f"apiId:{api_id}", "type:rework"]


# Deterministic mapping from codegen.yml `generate:` items to task lines.
# endpoint/request/response collapse into one line, per the template in
# feature-work-git-issue.md section 3.2.
_ENDPOINT_GROUP = ("endpoint", "request", "response")
_TASK_LINES = {
    "endpoint": "endpoint + request/response",
    "validator": "validator (ตาราง Validation ใน spec.md)",
    "handler": "handler (ตาม Behavior steps ใน spec.md ทุกข้อ)",
    "dependency-client": "dependency client (ตาม Dependencies ใน mapping.md)",
    "unit-tests": "unit tests ครอบ Acceptance Criteria ทุกข้อใน spec.md",
}
_TASK_LINES_QWEN = {
    "endpoint": "endpoint + request/response handler",
    "validator": "validator (rules from the Validation table in spec.md)",
    "handler": "handler (follow every Behavior step in spec.md, in order)",
    "dependency-client": "dependency client (per Dependencies in mapping.md)",
    "unit-tests": "unit tests covering every Acceptance Criterion in spec.md",
}


def tasks_from_generate(generate: list[str], profile: str = "default") -> list[str]:
    table = _TASK_LINES_QWEN if profile == "qwen" else _TASK_LINES
    lines = []
    endpoint_done = False
    for item in generate:
        if item in _ENDPOINT_GROUP:
            if not endpoint_done:
                lines.append(table["endpoint"])
                endpoint_done = True
            continue
        lines.append(table.get(item, f"{item} (ตาม spec.md)"))
    return lines


RULES_SECTION = """### Rules for the coding agent
- spec.md/mapping.md/contract คือ source of truth — ห้าม implement ต่างจากที่เขียน
- เจอข้อมูลไม่พอหรือขัดแย้งกัน: **ห้ามเดา** — comment บน issue นี้ + ติด label `spec-gap` + หยุดงานใบนี้
- ห้ามแก้ไฟล์นอก feature folder ของ API นี้ ยกเว้นที่ scaffold issue เตรียมไว้ให้"""

RULES_SECTION_QWEN = """### Rules for the coding agent
1. spec.md, mapping.md, and the OpenAPI contract are the source of truth. Do not implement anything that contradicts them.
2. If information is missing or contradictory: do NOT guess. Comment on this issue, add the label `spec-gap`, and stop work on this issue.
3. Do not edit any file outside the feature folder of this API, except shared files the scaffold issue prepared."""

FINISH_CHECKLIST_QWEN = """### Before you finish, check:
- [ ] Every Behavior step in spec.md is implemented in the handler.
- [ ] Every row in the Errors table has a matching error code path.
- [ ] Every Acceptance Criterion in spec.md has a unit test."""


def render_api_body(
    *,
    story_id: str,
    story_repo_path: str,
    spec_sha: str,
    service: str,
    codegen: dict,
    read_order_paths: list[str],
    blocked_by: list[int] | None = None,
    rework_of: int | None = None,
    profile: str = "default",
) -> str:
    """Per-API issue body, exactly per feature-work-git-issue.md section 3.2.
    The issue is a POINTER: no spec content is ever copied in."""
    api_id = codegen["apiId"]
    operation_id = codegen.get("operationId", "")

    rules_section = RULES_SECTION_QWEN if profile == "qwen" else RULES_SECTION
    read_order_header = (
        "**Read order** (read ONLY these files, in this order — do not read any other file):"
        if profile == "qwen"
        else "**Read order** (อ่านตามลำดับนี้เท่านั้น ไม่ต้องอ่านไฟล์อื่น):"
    )

    lines = [f"## {api_id}: {operation_id}", ""]
    if rework_of:
        lines += [f"**Rework of:** #{rework_of} — spec เปลี่ยนหลังจาก issue เดิมถูกปิดไปแล้ว", ""]
    if blocked_by:
        lines += ["**Blocked by:** " + ", ".join(f"#{n}" for n in blocked_by), ""]
    lines += [
        f"**Spec package (source of truth):** `{story_repo_path}` @ `{spec_sha}`",
        read_order_header,
    ]
    for i, path in enumerate(read_order_paths, start=1):
        suffix = ""
        if Path(path).name == "contract.openapi.yml" and operation_id:
            suffix = f" (เฉพาะ operationId: {operation_id})"
        lines.append(f"{i}. `{path}`{suffix}")
    lines += ["", "### Tasks"]
    for task in tasks_from_generate(codegen.get("generate", []), profile=profile):
        lines.append(f"- [ ] {task}")
    if profile == "qwen":
        lines += ["", FINISH_CHECKLIST_QWEN]
    lines += ["", rules_section, "", render_meta(story_id, api_id, spec_sha)]
    return "\n".join(lines) + "\n"


def render_scaffold_body(
    *,
    story_id: str,
    story_repo_path: str,
    spec_sha: str,
    service: str,
    codegens: list[dict],
    manifest: dict,
    profile: str = "default",
) -> str:
    """Scaffold issue body: project skeleton + every shared interface that
    appears in any codegen.yml `dependencies` of this service. Must be done
    before per-API issues start (prevents agents colliding on shared files)."""
    interfaces: dict[str, set[str]] = {}
    targets = set()
    for cg in codegens:
        t = cg.get("target", {})
        targets.add(f"{t.get('project', '?')} ({t.get('runtime', '?')})")
        for dep in cg.get("dependencies", []):
            interfaces.setdefault(dep["interface"], set()).add(dep["method"])

    conventions = (manifest.get("sharedContext") or {}).get("conventions", "")

    lines = [
        f"## Scaffold: {service}",
        "",
        f"**Spec package (source of truth):** `{story_repo_path}` @ `{spec_sha}`",
        f"**Target:** {', '.join(sorted(targets))}",
    ]
    if conventions:
        lines.append(f"**Conventions:** {conventions}")
    lines += ["", "### Tasks", "- [ ] project scaffold + DI registration ตาม target/architecture ใน codegen.yml ของ service นี้"]
    for iface in sorted(interfaces):
        methods = ", ".join(sorted(interfaces[iface]))
        lines.append(f"- [ ] shared interface `{iface}` ({methods}) — ประกาศ interface + DI wiring เท่านั้น ไม่ implement logic")
    lines += [
        "",
        "### Rules for the coding agent",
        "- issue นี้เตรียม shared files ให้ per-API issue ทุกใบของ service นี้ — ต้องเสร็จก่อนใบอื่นเริ่ม",
        "- signature ของ interface ยึดตาม `dependencies` ใน codegen.yml + Dependencies ใน mapping.md ของแต่ละ API",
        "- เจอข้อมูลไม่พอหรือขัดแย้งกัน: **ห้ามเดา** — comment บน issue นี้ + ติด label `spec-gap` + หยุดงานใบนี้",
        "",
        render_meta(story_id, scaffold_api_id(service), spec_sha),
    ]
    return "\n".join(lines) + "\n"
