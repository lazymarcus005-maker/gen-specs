#!/usr/bin/env python3
"""Compute codegen readiness gates per service (and gateway), per
rewrite-prompt.md section 8.

Critical gates (ALL must pass -- no averaging):
    noBlockingQuestions            no open, priority=blocking question affects this service
    requirementCoverage            every confirmed requirement impacting this service is
                                    referenced by at least one codegen.yml requirementRefs
    fieldMappingCompleteness       every leaf response field in the service's OpenAPI schema
                                    has a row in the matching API's mapping.md table
    dependencyContractCompleteness every dependency block in mapping.md has Timeout + Error mapping
    errorCompleteness              every row in an API's Errors table has an HTTP status and a
                                    non-empty Condition
    gatewayRouteMapping            every gateway-spec.md route targeting this service resolves
                                    to a real operationId in this service's contract
    sizeBudget                     no per-file or per-bundle budget violation (delegates to
                                    check_budget.py's logic) for this service's files

This script is deterministic and heuristic-based (regex / markdown table
parsing) by design -- semantic judgement calls belong to the `validator`
subagent, not here. Writes validation-report.yml and updates manifest.yml
service/gateway status fields.

Usage:
    python readiness.py --story <story-dir> [--write]

Without --write, prints the computed report to stdout and exits 0/1 based
on whether the *story* as a whole is codegen-ready. With --write, persists
validation-report.yml and updates manifest.yml, and always exits 0 (the
write succeeded) -- check the report's `status` field for readiness.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.spec_common import estimate_tokens, load_yaml, rel  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_budget  # noqa: E402
import check_links  # noqa: E402
import yaml  # noqa: E402
from lib import model_profile  # noqa: E402

PER_FILE_LIMIT = check_budget.DEFAULT_PER_FILE_LIMIT
PER_BUNDLE_LIMIT = check_budget.DEFAULT_PER_BUNDLE_LIMIT


# ---------------------------------------------------------------------------
# Markdown table parsing (shared heuristic for mapping.md / spec.md tables)
# ---------------------------------------------------------------------------

def parse_table_after_heading(text: str, heading: str) -> list[dict[str, str]]:
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("#") and heading.lower() in stripped.lower():
            start = i + 1
            break
    if start is None:
        return []

    section_lines = []
    for line in lines[start:]:
        if line.strip().startswith("#"):
            break
        section_lines.append(line)

    table_lines = [l for l in section_lines if l.strip().startswith("|")]
    if len(table_lines) < 2:
        return []

    header_cells = [c.strip() for c in table_lines[0].strip().strip("|").split("|")]
    rows = []
    for line in table_lines[2:]:  # skip header + separator row
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != len(header_cells):
            continue
        rows.append(dict(zip(header_cells, cells)))
    return rows


def parse_dependency_blocks(text: str) -> list[dict[str, str]]:
    """Parse '### DEP-xxx: Name' blocks from mapping.md into
    {id, name, body-lines-as-dict-of-flags}."""
    blocks = []
    lines = text.splitlines()
    current = None
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("### "):
            if current:
                blocks.append(current)
            current = {"header": stripped[4:].strip(), "hasTimeout": False, "hasErrorMapping": False}
            continue
        if current is not None:
            if stripped.lower().startswith("- timeout"):
                current["hasTimeout"] = True
            if stripped.lower().startswith("- error mapping"):
                current["hasErrorMapping"] = True
    if current:
        blocks.append(current)
    return blocks


# ---------------------------------------------------------------------------
# OpenAPI helpers
# ---------------------------------------------------------------------------

def collect_leaf_field_names(schema, names: set[str]) -> None:
    if not isinstance(schema, dict):
        return
    props = schema.get("properties")
    if isinstance(props, dict):
        for name, sub in props.items():
            sub = sub or {}
            if sub.get("type") == "object" or "properties" in sub:
                collect_leaf_field_names(sub, names)
            elif sub.get("type") == "array":
                collect_leaf_field_names(sub.get("items"), names)
            else:
                names.add(name)
    items = schema.get("items")
    if items:
        collect_leaf_field_names(items, names)


def response_schema_for_operation(contract: dict, operation_id: str):
    paths = (contract or {}).get("paths", {}) or {}
    for _route, methods in paths.items():
        if not isinstance(methods, dict):
            continue
        for _method, op in methods.items():
            if isinstance(op, dict) and op.get("operationId") == operation_id:
                responses = op.get("responses", {}) or {}
                ok = responses.get("200") or responses.get(200)
                if not ok:
                    return None
                return (((ok.get("content") or {}).get("application/json") or {}).get("schema"))
    return None


# ---------------------------------------------------------------------------
# Per-service gate evaluation
# ---------------------------------------------------------------------------

def discover_services(story_root: Path) -> list[str]:
    services_dir = story_root / "services"
    if not services_dir.exists():
        return []
    return sorted(p.name for p in services_dir.iterdir() if p.is_dir())


def api_dirs_for_service(story_root: Path, service: str) -> list[Path]:
    apis_dir = story_root / "services" / service / "apis"
    if not apis_dir.exists():
        return []
    return sorted(p for p in apis_dir.iterdir() if p.is_dir())


def gate_no_blocking_questions(story_root: Path, service: str) -> tuple[bool, list[str]]:
    questions = load_yaml(story_root / "questions.yml") or []
    blocking = []
    for q in questions:
        if q.get("priority") != "blocking" or q.get("status") != "open":
            continue
        affects = q.get("affects", [])
        if any(f"services/{service}/" in a for a in affects) or not affects:
            blocking.append(q["id"])
    return (len(blocking) == 0, blocking)


# Statuses that mean "still unresolved" -- these are excluded from the
# coverage check because they are not yet safe to build code from. Every
# other status (extracted, normalized, assumed, confirmed) came from a
# source without unresolved ambiguity and must end up referenced by some
# generated API, or the requirementCoverage gate would trivially pass on
# an empty set whenever nothing has been explicitly promoted to
# "confirmed" (which most requirements never are in the current design).
UNRESOLVED_STATUSES = {"needs-confirmation", "conflicted", "blocked", "deprecated"}


def gate_requirement_coverage(story_root: Path, service: str) -> tuple[bool, list[str]]:
    requirements = load_yaml(story_root / "requirements.yml") or []
    coverable = [
        r["id"] for r in requirements
        if r.get("status") not in UNRESOLVED_STATUSES and service in (r.get("impactedServices") or [])
    ]
    if not coverable:
        return (True, [])

    referenced: set[str] = set()
    for api_dir in api_dirs_for_service(story_root, service):
        codegen_file = api_dir / "codegen.yml"
        if codegen_file.exists():
            data = load_yaml(codegen_file) or {}
            referenced.update(data.get("requirementRefs", []))

    missing = [r for r in coverable if r not in referenced]
    return (len(missing) == 0, missing)


def gate_field_mapping(story_root: Path, service: str) -> tuple[bool, list[str]]:
    contract_file = story_root / "services" / service / "contract.openapi.yml"
    if not contract_file.exists():
        return (True, [])
    contract = load_yaml(contract_file) or {}

    issues = []
    for api_dir in api_dirs_for_service(story_root, service):
        codegen_file = api_dir / "codegen.yml"
        mapping_file = api_dir / "mapping.md"
        if not codegen_file.exists() or not mapping_file.exists():
            continue
        codegen_data = load_yaml(codegen_file) or {}
        op_id = codegen_data.get("operationId")
        schema = response_schema_for_operation(contract, op_id)
        if schema is None:
            continue

        leaf_fields: set[str] = set()
        collect_leaf_field_names(schema, leaf_fields)

        mapping_text = mapping_file.read_text(encoding="utf-8", errors="replace")
        mapping_rows = parse_table_after_heading(mapping_text, "Response Field Mapping")
        mapped_fields = {row.get("Target field", "").strip() for row in mapping_rows}

        missing = leaf_fields - mapped_fields
        for field in sorted(missing):
            issues.append(f"{rel(mapping_file, story_root)}: field '{field}' has no mapping source")

    return (len(issues) == 0, issues)


def gate_dependency_contracts(story_root: Path, service: str) -> tuple[bool, list[str]]:
    issues = []
    for api_dir in api_dirs_for_service(story_root, service):
        mapping_file = api_dir / "mapping.md"
        if not mapping_file.exists():
            continue
        text = mapping_file.read_text(encoding="utf-8", errors="replace")
        for block in parse_dependency_blocks(text):
            if not block["hasTimeout"]:
                issues.append(f"{rel(mapping_file, story_root)}: {block['header']} missing Timeout")
            if not block["hasErrorMapping"]:
                issues.append(f"{rel(mapping_file, story_root)}: {block['header']} missing Error mapping")
    return (len(issues) == 0, issues)


def gate_error_completeness(story_root: Path, service: str) -> tuple[bool, list[str]]:
    issues = []
    for api_dir in api_dirs_for_service(story_root, service):
        spec_file = api_dir / "spec.md"
        if not spec_file.exists():
            continue
        text = spec_file.read_text(encoding="utf-8", errors="replace")
        rows = parse_table_after_heading(text, "Errors")
        if not rows:
            issues.append(f"{rel(spec_file, story_root)}: no Errors table found")
            continue
        for row in rows:
            http = row.get("HTTP", "").strip()
            condition = row.get("Condition", "").strip()
            code = row.get("Error code", "").strip()
            if not http.isdigit():
                issues.append(f"{rel(spec_file, story_root)}: error {code or '?'} missing numeric HTTP status")
            if not condition:
                issues.append(f"{rel(spec_file, story_root)}: error {code or '?'} missing Condition")
    return (len(issues) == 0, issues)


def gate_gateway_route_mapping(story_root: Path, service: str) -> tuple[bool, list[str]]:
    gateway_spec = story_root / "gateway" / "gateway-spec.md"
    if not gateway_spec.exists():
        return (True, [])  # gateway not affected -- not this service's problem
    op_ids = check_links.collect_operation_ids(story_root)
    service_contract = story_root / "services" / service / "contract.openapi.yml"
    service_op_ids = set()
    if service_contract.exists():
        contract = load_yaml(service_contract) or {}
        for methods in (contract.get("paths") or {}).values():
            if not isinstance(methods, dict):
                continue
            for op in methods.values():
                if isinstance(op, dict) and "operationId" in op:
                    service_op_ids.add(op["operationId"])

    rows = parse_table_after_heading(
        gateway_spec.read_text(encoding="utf-8", errors="replace"), "Routes"
    )
    issues = []
    for row in rows:
        target = row.get("Target service", "").strip()
        if target != service:
            continue
        internal = row.get("Internal route", "")
        m = re.search(r"operationId:\s*([A-Za-z0-9_]+)", internal)
        if not m:
            issues.append(f"gateway/gateway-spec.md: route for {service} has no operationId reference")
            continue
        op = m.group(1)
        if op not in service_op_ids:
            issues.append(f"gateway/gateway-spec.md: operationId {op} not found in {service} contract")
    return (len(issues) == 0, issues)


def gate_size_budget(story_root: Path, service: str) -> tuple[bool, list[str]]:
    issues = []
    service_root = story_root / "services" / service
    if not service_root.exists():
        return (True, [])
    for path in service_root.rglob("*"):
        if not path.is_file():
            continue
        tokens = estimate_tokens(path.read_text(encoding="utf-8", errors="replace"))
        if tokens > PER_FILE_LIMIT:
            issues.append(f"{rel(path, story_root)}: {tokens} tokens exceeds per-file budget")
    for codegen_file in service_root.rglob("codegen.yml"):
        data = load_yaml(codegen_file) or {}
        total = 0
        for entry in data.get("readOrder", []):
            resolved = (codegen_file.parent / entry).resolve()
            if resolved.exists():
                total += estimate_tokens(resolved.read_text(encoding="utf-8", errors="replace"))
        if total > PER_BUNDLE_LIMIT:
            issues.append(f"{rel(codegen_file, story_root)}: context bundle {total} tokens exceeds budget")
    return (len(issues) == 0, issues)


SERVICE_GATES = {
    "noBlockingQuestions": gate_no_blocking_questions,
    "requirementCoverage": gate_requirement_coverage,
    "fieldMappingCompleteness": gate_field_mapping,
    "dependencyContractCompleteness": gate_dependency_contracts,
    "errorCompleteness": gate_error_completeness,
    "gatewayRouteMapping": gate_gateway_route_mapping,
    "sizeBudget": gate_size_budget,
}


def evaluate_service(story_root: Path, service: str) -> dict:
    gates = {}
    all_passed = True
    for name, fn in SERVICE_GATES.items():
        passed, items = fn(story_root, service)
        gates[name] = {"passed": passed} if not items else {"passed": passed, "items": items}
        all_passed = all_passed and passed
    return {"status": "ready" if all_passed else "blocked", "gates": gates}


def evaluate_gateway(story_root: Path) -> dict:
    gateway_dir = story_root / "gateway"
    if not gateway_dir.exists():
        return {"status": "not-applicable", "gates": {}}
    link_errors = check_links.check_gateway_routes(story_root, check_links.collect_operation_ids(story_root))
    passed = len(link_errors) == 0
    gates = {"routeMapping": {"passed": passed} if not link_errors else {"passed": passed, "items": link_errors}}
    return {"status": "ready" if passed else "blocked", "gates": gates}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--story", required=True, type=Path)
    parser.add_argument("--write", action="store_true", help="persist validation-report.yml and update manifest.yml")
    parser.add_argument("--profile", type=str, default=None,
                        help="model profile name (see model-profile.yml); sets PER_FILE/PER_BUNDLE limits from the profile")
    args = parser.parse_args()

    if args.profile is not None:
        global PER_FILE_LIMIT, PER_BUNDLE_LIMIT
        PER_FILE_LIMIT, PER_BUNDLE_LIMIT = model_profile.budget_limits(args.profile)

    story_root = args.story.resolve()
    if not story_root.is_dir():
        parser.error(f"not a directory: {story_root}")

    services = discover_services(story_root)
    service_results = {s: evaluate_service(story_root, s) for s in services}
    gateway_result = evaluate_gateway(story_root)

    all_ready = all(r["status"] == "ready" for r in service_results.values()) and gateway_result["status"] in (
        "ready", "not-applicable",
    )
    report = {
        "status": "codegen-ready" if all_ready else "blocked",
        "services": service_results,
        "gateway": gateway_result,
    }

    print(json.dumps(report, indent=2, ensure_ascii=False))

    if args.write:
        report_file = story_root / "validation-report.yml"
        with report_file.open("w", encoding="utf-8") as f:
            yaml.safe_dump(report, f, allow_unicode=True, sort_keys=False)

        manifest_file = story_root / "manifest.yml"
        if manifest_file.exists():
            manifest = load_yaml(manifest_file) or {}
            manifest["status"] = report["status"]
            if manifest.get("gateway", {}).get("affected"):
                manifest["gateway"]["status"] = gateway_result["status"]
            for svc in manifest.get("services", []):
                result = service_results.get(svc["id"])
                if not result:
                    continue
                svc["status"] = result["status"]
                for api in svc.get("apis", []):
                    api["status"] = result["status"]
                    codegen_file = story_root / Path(api["path"])
                    blocked_by = (load_yaml(codegen_file) or {}).get("blockedBy", []) if codegen_file.exists() else []
                    if blocked_by:
                        api["blockedBy"] = blocked_by
                    else:
                        api.pop("blockedBy", None)
            with manifest_file.open("w", encoding="utf-8") as f:
                yaml.safe_dump(manifest, f, allow_unicode=True, sort_keys=False)

        print(f"\nwrote {rel(report_file, story_root)}" + (f" and updated manifest.yml" if manifest_file.exists() else ""))
        return 0

    return 0 if all_ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
