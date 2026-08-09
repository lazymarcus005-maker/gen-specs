"""Load per-model token budget profiles for the API Spec Pipeline.

A profile is a named entry in a YAML file at the repository root that holds
``per_file_tokens`` and ``per_bundle_tokens`` limits (plus informational
provider/model/temperature fields used by the agent harness). Scripts such as
``check_budget.py`` and ``readiness.py`` consult this module so that weaker
models (e.g. Qwen 3.6 35B Q4 on Ollama) can be given tighter budgets than the
original 1500/6000 defaults.

Profile selection order (first wins):

1. an explicit ``name`` argument passed to :func:`load_profile` /
   :func:`budget_limits`;
2. the ``MODEL_PROFILE`` environment variable;
3. the literal ``"default"`` profile.

The YAML is read from ``model-profile.yml`` next to the repo root if present,
otherwise from the shipped ``model-profile.example.yml``. If neither file
exists a small hardcoded default dict is returned so the scripts keep working
in a fresh checkout.

Usage::

    from lib.model_profile import load_profile, budget_limits, available_profiles

    per_file, per_bundle = budget_limits("qwen-35b-q4")
    profile = load_profile()  # respects MODEL_PROFILE env var, else "default"
    names = available_profiles()
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml

PROFILES_PATH = Path(__file__).resolve().parent.parent.parent / "model-profile.yml"
EXAMPLE_PATH = PROFILES_PATH.parent / "model-profile.example.yml"

_HARDCODED_DEFAULT = {
    "per_file_tokens": 1500,
    "per_bundle_tokens": 6000,
    "provider": "any",
    "model": "",
    "temperature": 0.2,
    "notes": "Hardcoded fallback profile (no model-profile.yml or example file found).",
}


def _load_file() -> dict:
    """Load the YAML profile store, preferring the user file over the
    shipped example. Returns ``{"profiles": {default: {...}}}`` as a last
    resort."""
    for candidate in (PROFILES_PATH, EXAMPLE_PATH):
        if candidate.exists():
            try:
                data = yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError:
                continue
            if isinstance(data, dict) and isinstance(data.get("profiles"), dict):
                return data
    return {"profiles": {"default": dict(_HARDCODED_DEFAULT)}}


def _resolve_name(name: str | None) -> str:
    if name is not None:
        return name
    return os.environ.get("MODEL_PROFILE", "default")


def load_profile(name: str | None = None) -> dict:
    """Return the profile dict for ``name`` (or MODEL_PROFILE/"default").

    Raises :class:`KeyError` listing available profile names if the requested
    profile is not present in the loaded file.
    """
    profiles = _load_file().get("profiles", {}) or {}
    resolved = _resolve_name(name)
    if resolved not in profiles:
        available = ", ".join(sorted(profiles)) or "<none>"
        raise KeyError(f"unknown model profile: {resolved!r} (available: {available})")
    return profiles[resolved]


def available_profiles() -> list[str]:
    """Return the sorted list of profile names defined in the loaded file."""
    profiles = _load_file().get("profiles", {}) or {}
    return sorted(profiles)


def budget_limits(profile_name: str | None = None) -> tuple[int, int]:
    """Return ``(per_file_tokens, per_bundle_tokens)`` for the given profile.

    Missing fields fall back to ``(1500, 6000)`` so partial profile files do
    not break the budget checks.
    """
    profile = load_profile(profile_name)
    per_file = profile.get("per_file_tokens", 1500)
    per_bundle = profile.get("per_bundle_tokens", 6000)
    return (int(per_file), int(per_bundle))