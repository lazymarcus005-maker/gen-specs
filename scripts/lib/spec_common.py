"""Shared helpers for the API Spec Pipeline validation scripts.

Layout assumed (see rewrite-prompt.md section 4):

story-xxxx-specs/
    sources.yml
    requirements.yml
    questions.yml
    decisions.yml
    manifest.yml
    diagrams/*.mmd
    gateway/gateway-contract.openapi.yml
    gateway/gateway-spec.md
    services/<service>/contract.openapi.yml
    services/<service>/apis/<api>/spec.md
    services/<service>/apis/<api>/mapping.md
    services/<service>/apis/<api>/codegen.yml
    validation-report.yml
    .state/state.json
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SCRIPTS_DIR.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"

# filename (basename) -> schema file under schemas/
SCHEMA_BY_BASENAME = {
    "sources.yml": "sources.schema.json",
    "requirements.yml": "requirements.schema.json",
    "questions.yml": "questions.schema.json",
    "decisions.yml": "decisions.schema.json",
    "manifest.yml": "manifest.schema.json",
    "codegen.yml": "codegen.schema.json",
}

# Story-level files that must exist at the workspace root
STORY_LEVEL_FILES = [
    "sources.yml",
    "requirements.yml",
    "questions.yml",
    "decisions.yml",
    "manifest.yml",
]

ID_PATTERNS = {
    "REQ": re.compile(r"\bREQ-[0-9]{3,}\b"),
    "DEC": re.compile(r"\bDEC-[0-9]{3,}\b"),
    "Q": re.compile(r"\bQ-[0-9]{3,}\b"),
    "DIA": re.compile(r"\bDIA-[0-9]{3,}\b"),
    "SRC": re.compile(r"\bSRC-[0-9]{3,}\b"),
}


def load_yaml(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def schema_for_file(path: Path) -> Path | None:
    """Resolve which JSON Schema applies to a given artifact file, or None
    if the file type has no schema (e.g. spec.md, contract.openapi.yml)."""
    basename = path.name
    schema_name = SCHEMA_BY_BASENAME.get(basename)
    if schema_name:
        return SCHEMAS_DIR / schema_name
    return None


def find_story_dirs(root: Path) -> list[Path]:
    return sorted(p for p in root.glob("story-*-specs") if p.is_dir())


def find_story_root(start: Path) -> Path | None:
    """Walk up from `start` until a directory named story-*-specs is found,
    or `start` itself is inside one."""
    cur = start.resolve()
    if cur.is_file():
        cur = cur.parent
    while True:
        if cur.name.startswith("story-") and cur.name.endswith("-specs"):
            return cur
        if cur.parent == cur:
            return None
        cur = cur.parent


def iter_artifact_files(story_root: Path):
    """Yield every artifact file in a story workspace that is subject to
    validation (excludes .state/ internals and validation-report.yml itself,
    which is a script output, not an input)."""
    skip_dirs = {".state", ".issues"}
    for path in sorted(story_root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in skip_dirs for part in path.relative_to(story_root).parts):
            continue
        if path.name == "validation-report.yml":
            continue
        if path.suffix in (".yml", ".yaml", ".md", ".mmd"):
            yield path


def rel(path: Path, base: Path) -> str:
    return path.resolve().relative_to(base.resolve()).as_posix()


def extract_ids(text: str, prefix: str) -> set[str]:
    pattern = ID_PATTERNS[prefix]
    return set(pattern.findall(text))


def estimate_tokens(text: str) -> int:
    """Cheap token estimate (~4 chars/token for English, denser for Thai).
    Good enough for a budget *warning* gate, not a billing calculation."""
    return max(1, len(text) // 4)
