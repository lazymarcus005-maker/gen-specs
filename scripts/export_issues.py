#!/usr/bin/env python3
"""Export a codegen-ready spec package to Git Issues (feature-work-git-issue.md).

Usage:
    python export_issues.py --story <dir>                          # dry-run plan for ALL ready services
    python export_issues.py --story <dir> --service <name>         # dry-run plan for one service
    python export_issues.py --story <dir> --service <name> --live  # actually create/update issues
    ... [--repo org/repo] [--tracker github] [--json]

Behaviour rules (section 7 of the feature doc):
- Dry-run is the DEFAULT posture: without --live nothing external is
  called and nothing under .issues/ is written.
- --live requires --service: issues are exported one service at a time,
  in serviceGenerationOrder, with the user confirming each service in the
  /spec-export-issues command wrapper. The script enforces this
  structurally by refusing --live without --service.
- Issues are pointers (path + pinned commit SHA), never spec copies.
- Idempotent: existing issues are found via .issues/issues-state.json and,
  as a fallback, the spec-issue-meta line on the tracker -- re-running
  updates or skips, never duplicates.
- Never touches .state/ (the original pipeline's store).
- Every external action appends one record to .issues/issues.log.jsonl.

Exit codes: 0 = ok, 1 = precondition failed or export error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import issues_store as ist  # noqa: E402
from lib.issue_tracker import Tracker, TrackerError, get_tracker, parse_meta  # noqa: E402
from lib.issues_common import (  # noqa: E402
    GitError,
    api_labels,
    api_title,
    dirty_spec_paths,
    find_repo_root,
    head_sha,
    read_order_repo_paths,
    render_api_body,
    render_scaffold_body,
    run_git,
    scaffold_api_id,
    scaffold_labels,
    scaffold_title,
    story_rel,
)
from lib.spec_common import load_yaml  # noqa: E402


class PreconditionError(Exception):
    pass


# ---------------------------------------------------------------------------
# preconditions (feature doc section 2)
# ---------------------------------------------------------------------------

def check_preconditions(story_root: Path, manifest: dict, service: str | None) -> tuple[Path, str]:
    """Returns (repo_root, spec_sha) or raises PreconditionError."""
    problems = []

    services = {s["id"]: s for s in manifest.get("services", [])}
    if service is not None:
        svc = services.get(service)
        if svc is None:
            problems.append(f"service '{service}' not found in manifest.yml")
        elif svc.get("status") != "ready":
            problems.append(f"service '{service}' has status '{svc.get('status')}' -- only 'ready' services can be exported")
    else:
        if manifest.get("status") != "codegen-ready":
            problems.append(
                f"manifest status is '{manifest.get('status')}', not 'codegen-ready' -- "
                "run /spec-run to completion, or export a single ready service with --service"
            )

    try:
        repo_root = find_repo_root(story_root)
    except GitError as exc:
        raise PreconditionError(f"story workspace is not inside a git repository: {exc}") from exc

    dirty = dirty_spec_paths(repo_root, story_root)
    if dirty:
        problems.append(
            "spec package has uncommitted changes -- commit them first so the pinned SHA "
            "points at real content:\n    " + "\n    ".join(dirty)
        )

    if problems:
        raise PreconditionError("\n".join(problems))

    return repo_root, head_sha(repo_root)


def detect_repo_slug(repo_root: Path) -> str | None:
    """Derive 'org/repo' from the origin remote, if any."""
    try:
        url = run_git(repo_root, "remote", "get-url", "origin").strip()
    except GitError:
        return None
    for pattern in ("github.com/", "github.com:", "gitlab.com/", "gitlab.com:"):
        if pattern in url:
            slug = url.split(pattern, 1)[1]
            return slug.removesuffix(".git").strip("/")
    return None


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------

def build_plan(story_root: Path, repo_root: Path, manifest: dict, spec_sha: str, only_service: str | None) -> list[dict]:
    """Compute the full set of issues that SHOULD exist, in creation order.
    Pure in-memory: no tracker access, no writes."""
    story_id = manifest["storyId"]
    story_path = story_rel(repo_root, story_root)
    order = manifest.get("serviceGenerationOrder") or [s["id"] for s in manifest.get("services", [])]
    services = {s["id"]: s for s in manifest.get("services", [])}

    plan = []
    for svc_id in order:
        svc = services.get(svc_id)
        if svc is None:
            continue
        if only_service and svc_id != only_service:
            continue
        if svc.get("status") != "ready":
            plan.append({"service": svc_id, "skipped": True, "reason": f"status is '{svc.get('status')}'"})
            continue

        apis = sorted(svc.get("apis", []), key=lambda a: a.get("generationOrder", 0))
        codegens = []
        for api in apis:
            codegen_path = (story_root / api["path"]).resolve()
            codegens.append((api, load_yaml(codegen_path) or {}, codegen_path))

        scaffold = {
            "kind": "scaffold",
            "service": svc_id,
            "apiId": scaffold_api_id(svc_id),
            "title": scaffold_title(svc_id),
            "labels": scaffold_labels(svc_id),
            "blockedBy": [],
            "body": render_scaffold_body(
                story_id=story_id, story_repo_path=story_path, spec_sha=spec_sha,
                service=svc_id, codegens=[cg for _, cg, _ in codegens], manifest=manifest,
            ),
        }
        entry = {"service": svc_id, "skipped": False, "issues": [scaffold]}

        for api, codegen, codegen_path in codegens:
            read_paths = read_order_repo_paths(repo_root, story_root, codegen_path)
            entry["issues"].append({
                "kind": "api",
                "service": svc_id,
                "apiId": codegen.get("apiId", api["id"]),
                "title": api_title(codegen.get("apiId", api["id"]), codegen.get("operationId", "")),
                "labels": api_labels(svc_id, codegen.get("apiId", api["id"])),
                # blockedBy the scaffold issue only: manifest/codegen carry no
                # intra-service API-to-API dependency signal (their blockedBy
                # is Q- ids); creation order already follows generationOrder.
                "blockedBy": ["scaffold"],
                "codegen": codegen,
                "codegenPath": str(codegen_path),
                "readOrderPaths": read_paths,
            })
        plan.append(entry)
    return plan


def resolve_actions(plan: list[dict], state: dict | None, tracker: Tracker | None, spec_sha: str) -> None:
    """Annotate each planned issue with the action export will take:
    create | update | skip (up-to-date) | skip-diverged.
    Uses local state first, then (live only) the tracker's spec-issue-meta
    lines as a fallback so a lost .issues/ dir cannot cause duplicates."""
    remote_by_key: dict[tuple[str, str], dict] = {}
    if tracker is not None:
        for issue in tracker.list_managed_issues():
            meta = parse_meta(issue.get("body", ""))
            if meta:
                remote_by_key[(meta.get("storyId"), meta.get("apiId"))] = issue

    for entry in plan:
        if entry.get("skipped"):
            continue
        svc_state = (state or {}).get("services", {}).get(entry["service"], {})
        for issue in entry["issues"]:
            existing_number = None
            recorded_sha = None
            if issue["kind"] == "scaffold":
                existing_number = svc_state.get("scaffoldIssue")
                recorded_sha = svc_state.get("scaffoldSpecSha")
            else:
                api_state = svc_state.get("apis", {}).get(issue["apiId"])
                if api_state:
                    existing_number = api_state.get("issue")
                    recorded_sha = api_state.get("specSha")

            if existing_number is None and state is not None:
                remote = remote_by_key.get((state.get("storyId"), issue["apiId"]))
                if remote:
                    existing_number = remote["number"]
                    recorded_sha = (parse_meta(remote["body"]) or {}).get("specSha")

            if existing_number is None:
                issue["action"] = "create"
            elif recorded_sha == spec_sha:
                issue["action"] = "skip"
                issue["number"] = existing_number
            else:
                issue["action"] = "update"
                issue["number"] = existing_number


# ---------------------------------------------------------------------------
# export (live)
# ---------------------------------------------------------------------------

def export_service(
    story_root: Path,
    repo_root: Path,
    manifest: dict,
    entry: dict,
    spec_sha: str,
    tracker: Tracker,
    state: dict,
) -> list[str]:
    """Create/update all issues of one service. Returns human-readable
    result lines. Mutates + saves state, appends to the log."""
    story_id = manifest["storyId"]
    story_path = story_rel(repo_root, story_root)
    svc_id = entry["service"]
    svc_state = ist.service_entry(state, svc_id)
    results = []
    scaffold_number = None

    for issue in entry["issues"]:
        blocked_by_numbers = [scaffold_number] if issue["blockedBy"] == ["scaffold"] and scaffold_number else []

        if issue["kind"] == "scaffold":
            body = issue["body"]
        else:
            body = render_api_body(
                story_id=story_id, story_repo_path=story_path, spec_sha=spec_sha,
                service=svc_id, codegen=issue["codegen"],
                read_order_paths=issue["readOrderPaths"],
                blocked_by=blocked_by_numbers,
            )
        checksum = ist.body_checksum(body)

        if issue["action"] == "skip":
            results.append(f"  = #{issue['number']} {issue['title']} (up-to-date, skipped)")
            # still (re)record the entry -- this is how state is rebuilt from
            # the tracker's meta lines after a lost .issues/ directory
            if issue["kind"] == "scaffold":
                scaffold_number = issue["number"]
                svc_state.setdefault("scaffoldIssue", issue["number"])
                svc_state.setdefault("scaffoldSpecSha", spec_sha)
                svc_state.setdefault("scaffoldBodyChecksum", checksum)
            else:
                svc_state.setdefault("apis", {}).setdefault(issue["apiId"], {
                    "issue": issue["number"], "state": "open",
                    "specSha": spec_sha, "bodyChecksum": checksum,
                })
            continue

        if issue["action"] == "update":
            number = issue["number"]
            # Respect work in progress: never silently overwrite a body that
            # differs from what we last wrote (safety rule, section 7).
            remote = tracker.get_issue(number)
            last_checksum = (
                svc_state.get("scaffoldBodyChecksum") if issue["kind"] == "scaffold"
                else svc_state.get("apis", {}).get(issue["apiId"], {}).get("bodyChecksum")
            )
            if last_checksum and ist.body_checksum(remote["body"]) != last_checksum:
                results.append(
                    f"  ! #{number} {issue['title']} DIVERGED (body edited on tracker) -- "
                    "not overwritten; use /spec-sync-issues to reconcile"
                )
                ist.append_log(story_root, {
                    "action": "skip-diverged", "dryRun": False, "issueNumber": number,
                    "apiId": issue["apiId"], "specSha": spec_sha,
                })
                if issue["kind"] == "scaffold":
                    scaffold_number = number
                continue
            tracker.update_body(number, body)
            ist.append_log(story_root, {
                "action": "update", "dryRun": False, "issueNumber": number,
                "apiId": issue["apiId"], "specSha": spec_sha, "bodyChecksum": checksum,
            })
            results.append(f"  ~ #{number} {issue['title']} (updated, pinned {spec_sha[:7]})")
        else:  # create
            number = tracker.create_issue(issue["title"], body, issue["labels"])
            ist.append_log(story_root, {
                "action": "create", "dryRun": False, "issueNumber": number,
                "apiId": issue["apiId"], "specSha": spec_sha, "bodyChecksum": checksum,
            })
            results.append(f"  + #{number} {issue['title']} (created)")

        if issue["kind"] == "scaffold":
            scaffold_number = number
            svc_state["scaffoldIssue"] = number
            svc_state["scaffoldSpecSha"] = spec_sha
            svc_state["scaffoldBodyChecksum"] = checksum
        else:
            svc_state.setdefault("apis", {})[issue["apiId"]] = {
                "issue": number, "state": "open", "specSha": spec_sha, "bodyChecksum": checksum,
            }

    svc_state["status"] = "exported"
    state["specSha"] = spec_sha
    ist.save_state(story_root, state)
    return results


# ---------------------------------------------------------------------------
# output
# ---------------------------------------------------------------------------

def print_plan(plan: list[dict], spec_sha: str, live: bool) -> None:
    mode = "LIVE" if live else "DRY-RUN (no issue will be created -- pass --live to execute)"
    print(f"Export plan @ {spec_sha[:7]}  [{mode}]\n")
    for entry in plan:
        if entry.get("skipped"):
            print(f"service {entry['service']}: SKIPPED -- {entry['reason']}\n")
            continue
        print(f"service {entry['service']}: {len(entry['issues'])} issue(s)")
        for issue in entry["issues"]:
            action = issue.get("action", "create")
            marker = {"create": "+", "update": "~", "skip": "="}.get(action, "?")
            blocked = "  blockedBy: scaffold" if issue["blockedBy"] else ""
            number = f" #{issue['number']}" if issue.get("number") else ""
            print(f"  {marker} [{action}]{number} {issue['title']}")
            print(f"      labels: {', '.join(issue['labels'])}{blocked}")
        print()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--story", required=True, type=Path)
    parser.add_argument("--service", default=None, help="export only this service (required with --live)")
    parser.add_argument("--live", action="store_true", help="actually create/update issues (default: dry-run)")
    parser.add_argument("--repo", default=None, help="tracker repo slug, e.g. org/repo (default: from origin remote)")
    parser.add_argument("--tracker", default="github", choices=["github", "gitlab"])
    parser.add_argument("--json", action="store_true", help="print the plan as JSON (dry-run only)")
    args = parser.parse_args()

    story_root = args.story.resolve()
    if not story_root.is_dir():
        parser.error(f"not a directory: {story_root}")
    manifest_path = story_root / "manifest.yml"
    if not manifest_path.exists():
        print(f"precondition failed: {manifest_path} not found", file=sys.stderr)
        return 1
    manifest = load_yaml(manifest_path) or {}

    if args.live and not args.service:
        print(
            "precondition failed: --live requires --service <name> -- issues are exported "
            "one service at a time (confirm each service before firing)",
            file=sys.stderr,
        )
        return 1

    try:
        repo_root, spec_sha = check_preconditions(story_root, manifest, args.service)
    except PreconditionError as exc:
        print(f"precondition failed:\n{exc}", file=sys.stderr)
        return 1

    repo = args.repo or detect_repo_slug(repo_root)
    if repo is None:
        print("precondition failed: cannot derive tracker repo from origin remote -- pass --repo org/repo", file=sys.stderr)
        return 1

    state = ist.load_state(story_root) if ist.has_state(story_root) else None
    plan = build_plan(story_root, repo_root, manifest, spec_sha, args.service)
    if not any(not e.get("skipped") for e in plan):
        print("nothing to export: no ready service in scope", file=sys.stderr)
        return 1

    tracker = None
    if args.live:
        tracker = get_tracker(args.tracker, repo)
        try:
            tracker.check_access()
        except TrackerError as exc:
            print(f"precondition failed: tracker not reachable: {exc}", file=sys.stderr)
            return 1

    resolve_actions(plan, state, tracker, spec_sha)

    if not args.live:
        if args.json:
            printable = [
                {**e, "issues": [{k: v for k, v in i.items() if k not in ("codegen", "body")} for i in e.get("issues", [])]}
                if not e.get("skipped") else e
                for e in plan
            ]
            print(json.dumps(printable, indent=2, ensure_ascii=False))
        else:
            print_plan(plan, spec_sha, live=False)
        return 0

    # live export -- exactly one service (enforced above)
    if state is None:
        state = ist.init_state(manifest["storyId"], args.tracker, repo, spec_sha)
    state["tracker"] = args.tracker
    state["repo"] = repo

    print_plan(plan, spec_sha, live=True)
    for entry in plan:
        if entry.get("skipped"):
            continue
        results = export_service(story_root, repo_root, manifest, entry, spec_sha, tracker, state)
        print(f"exported service {entry['service']}:")
        for line in results:
            print(line)
    print(f"\nrecorded in {ist.state_file(story_root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
