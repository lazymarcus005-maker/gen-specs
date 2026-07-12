#!/usr/bin/env python3
"""Sync exported Git Issues after the spec package changed
(feature-work-git-issue.md section 5).

Usage:
    python sync_issues.py --story <dir>           # dry-run: show what WOULD happen
    python sync_issues.py --story <dir> --live    # actually comment/update/create

Logic:
    old SHA  = per-issue specSha recorded in .issues/issues-state.json
    new SHA  = current git HEAD (spec package must be committed, same
               precondition as export)
    affected = issues whose readOrder file set intersects
               `git diff --name-only <old> <new> -- <story>`

Per affected issue:
    open + untouched (body matches our last checksum, no comments)
        -> update pinned SHA in body + comment "spec updated: <files>"
    open + touched (body diverged OR has comments -- someone is working)
        -> comment + add label `spec-updated`, NEVER overwrite the body
    spec files missing at HEAD (API removed/moved)
        -> comment + label, reconcile manually, never crash
    closed (code already merged)
        -> create a new `type:rework` issue referencing the original

Issues whose files did not change are never touched (no mass-update).
Notification-only actions are idempotent: the audit log records which
issues were already notified for a given SHA, so re-running --live never
posts the same comment twice. A service left with notification-only
issues is marked `out-of-sync` in issues-state.json (back to `exported`
once a later sync updates everything).

The script never closes issues. Every external action is appended to
.issues/issues.log.jsonl. Dry-run READS issue state from the tracker
(needed to classify) but mutates nothing.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import issues_store as ist  # noqa: E402
from lib.issue_tracker import Tracker, TrackerError, get_tracker  # noqa: E402
from lib.issues_common import (  # noqa: E402
    GitError,
    changed_files_between,
    dirty_spec_paths,
    find_repo_root,
    head_sha,
    read_order_repo_paths,
    render_api_body,
    render_scaffold_body,
    rework_labels,
    scaffold_watch_paths,
    story_rel,
)
from lib.spec_common import load_yaml  # noqa: E402


def build_sync_plan(story_root: Path, repo_root: Path, manifest: dict, state: dict, new_sha: str) -> list[dict]:
    """One entry per exported issue that needs attention. Pure in-memory."""
    plan = []
    services_by_id = {s["id"]: s for s in manifest.get("services", [])}

    for svc_id, svc_state in state.get("services", {}).items():
        if svc_state.get("status") == "not-exported":
            continue
        svc = services_by_id.get(svc_id, {})
        apis_by_id = {}
        for api in svc.get("apis", []):
            codegen_path = (story_root / api["path"]).resolve()
            apis_by_id[api["id"]] = codegen_path

        # scaffold issue: affected iff any codegen.yml of the service changed
        scaffold_number = svc_state.get("scaffoldIssue")
        if scaffold_number:
            old = svc_state.get("scaffoldSpecSha", state["specSha"])
            if old != new_sha:
                changed = changed_files_between(repo_root, old, new_sha, story_root)
                watch = set(scaffold_watch_paths(repo_root, story_root, svc_id, manifest))
                hits = sorted(changed & watch)
                if hits:
                    plan.append({
                        "kind": "scaffold", "service": svc_id, "apiId": f"scaffold:{svc_id}",
                        "issue": scaffold_number, "oldSha": old, "changedFiles": hits,
                        "lastChecksum": svc_state.get("scaffoldBodyChecksum"),
                    })

        for api_id, api_state in svc_state.get("apis", {}).items():
            old = api_state.get("specSha", state["specSha"])
            if old == new_sha:
                continue
            changed = changed_files_between(repo_root, old, new_sha, story_root)
            codegen_path = apis_by_id.get(api_id)
            if codegen_path is None or not codegen_path.exists():
                plan.append({
                    "kind": "api", "service": svc_id, "apiId": api_id,
                    "issue": api_state["issue"], "oldSha": old,
                    "changedFiles": [], "missing": True,
                    "lastChecksum": api_state.get("bodyChecksum"),
                })
                continue
            watch = set(read_order_repo_paths(repo_root, story_root, codegen_path))
            hits = sorted(changed & watch)
            if not hits:
                continue  # files unchanged -> never touch the issue
            plan.append({
                "kind": "api", "service": svc_id, "apiId": api_id,
                "issue": api_state["issue"], "oldSha": old, "changedFiles": hits,
                "codegenPath": codegen_path,
                "lastChecksum": api_state.get("bodyChecksum"),
            })
    return plan


def notified_issue_numbers(story_root: Path, new_sha: str) -> set[int]:
    """Issue numbers we already commented on for THIS target SHA (from the
    audit log). Makes notification-only sync actions idempotent: re-running
    --live never posts the same 'spec updated' comment twice."""
    numbers: set[int] = set()
    log_path = ist.log_file(story_root)
    if not log_path.exists():
        return numbers
    for line in log_path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("action") == "comment" and rec.get("specSha") == new_sha and not rec.get("dryRun"):
            numbers.add(rec.get("issueNumber"))
    return numbers


def classify(item: dict, tracker: Tracker, notified: set[int]) -> dict:
    """Fetch remote issue and decide the sync action. Returns the item
    annotated with: remote, action in {update-body, comment-only, rework,
    report-diverged, report-missing, skip-notified}."""
    remote = tracker.get_issue(item["issue"])
    item["remote"] = remote

    if remote["state"] == "closed":
        item["action"] = "rework"
        return item

    diverged = bool(item.get("lastChecksum")) and ist.body_checksum(remote["body"]) != item["lastChecksum"]
    item["diverged"] = diverged
    in_progress = remote["commentCount"] > 0

    if item.get("missing"):
        # spec files for this API no longer exist at HEAD -- can only notify
        item["action"] = "report-missing"
    elif diverged:
        # user edited the issue on the tracker -- report loudly, never overwrite
        item["action"] = "report-diverged"
    elif in_progress:
        item["action"] = "comment-only"
    else:
        item["action"] = "update-body"

    # notification-only actions we already delivered for this SHA
    if item["action"] in ("comment-only", "report-diverged", "report-missing") and item["issue"] in notified:
        item["action"] = "skip-notified"
    return item


def sync_comment_text(changed_files: list[str], old_sha: str, new_sha: str) -> str:
    lines = [f"spec updated: `{old_sha[:7]}` -> `{new_sha[:7]}`", "", "Changed files in this issue's read order:"]
    lines += [f"- `{f}`" for f in changed_files]
    return "\n".join(lines) + "\n"


def execute(
    story_root: Path,
    repo_root: Path,
    manifest: dict,
    state: dict,
    items: list[dict],
    new_sha: str,
    tracker: Tracker,
) -> list[str]:
    story_id = manifest["storyId"]
    story_path = story_rel(repo_root, story_root)
    results = []
    # services where at least one issue could NOT be brought fully in line
    # (notification-only outcomes) -- reported as out-of-sync in the state
    stale_services: set[str] = set()

    for item in items:
        number = item["issue"]
        svc_state = state["services"][item["service"]]
        comment = sync_comment_text(item["changedFiles"], item["oldSha"], new_sha)

        if item["action"] == "skip-notified":
            stale_services.add(item["service"])
            results.append(f"  = #{number} {item['apiId']}: already notified for {new_sha[:7]} -- skipped")
            continue

        if item["action"] == "report-missing":
            stale_services.add(item["service"])
            tracker.comment(number, comment + "\n**Note:** spec files for this API no longer exist at the new SHA -- the API may have been removed or moved. Reconcile manually.")
            tracker.add_labels(number, ["spec-updated"])
            ist.append_log(story_root, {"action": "comment", "dryRun": False, "issueNumber": number,
                                        "apiId": item["apiId"], "specSha": new_sha, "missing": True,
                                        "labelsAdded": ["spec-updated"]})
            results.append(f"  ! #{number} {item['apiId']}: spec files MISSING at HEAD -- commented + labeled spec-updated")
            continue

        if item["action"] == "report-diverged":
            stale_services.add(item["service"])
            tracker.comment(number, comment + "\n**Note:** issue body was edited outside the exporter -- pinned SHA NOT auto-updated. Reconcile manually.")
            tracker.add_labels(number, ["spec-updated"])
            ist.append_log(story_root, {"action": "comment", "dryRun": False, "issueNumber": number,
                                        "apiId": item["apiId"], "specSha": new_sha, "diverged": True,
                                        "labelsAdded": ["spec-updated"]})
            results.append(f"  ! #{number} {item['apiId']}: DIVERGED -- commented + labeled spec-updated, body untouched")
            continue

        if item["action"] == "comment-only":
            stale_services.add(item["service"])
            tracker.comment(number, comment)
            tracker.add_labels(number, ["spec-updated"])
            ist.append_log(story_root, {"action": "comment", "dryRun": False, "issueNumber": number,
                                        "apiId": item["apiId"], "specSha": new_sha,
                                        "labelsAdded": ["spec-updated"]})
            results.append(f"  ~ #{number} {item['apiId']}: work in progress -- commented + labeled spec-updated")
            continue

        if item["action"] == "update-body":
            if item["kind"] == "scaffold":
                svc = next(s for s in manifest["services"] if s["id"] == item["service"])
                codegen_paths = [(story_root / a["path"]).resolve() for a in svc.get("apis", [])]
                codegens = [load_yaml(p) or {} for p in codegen_paths if p.exists()]
                body = render_scaffold_body(
                    story_id=story_id, story_repo_path=story_path, spec_sha=new_sha,
                    service=item["service"], codegens=codegens, manifest=manifest,
                )
            else:
                codegen = load_yaml(item["codegenPath"]) or {}
                read_paths = read_order_repo_paths(repo_root, story_root, item["codegenPath"])
                blocked = [svc_state["scaffoldIssue"]] if svc_state.get("scaffoldIssue") else []
                body = render_api_body(
                    story_id=story_id, story_repo_path=story_path, spec_sha=new_sha,
                    service=item["service"], codegen=codegen,
                    read_order_paths=read_paths, blocked_by=blocked,
                )
            checksum = ist.body_checksum(body)
            tracker.update_body(number, body)
            tracker.comment(number, comment)
            ist.append_log(story_root, {"action": "update", "dryRun": False, "issueNumber": number,
                                        "apiId": item["apiId"], "specSha": new_sha, "bodyChecksum": checksum})
            if item["kind"] == "scaffold":
                svc_state["scaffoldSpecSha"] = new_sha
                svc_state["scaffoldBodyChecksum"] = checksum
            else:
                svc_state["apis"][item["apiId"]].update({"specSha": new_sha, "bodyChecksum": checksum})
            results.append(f"  ~ #{number} {item['apiId']}: body re-pinned to {new_sha[:7]} + comment")
            continue

        if item["action"] == "rework":
            codegen = load_yaml(item["codegenPath"]) or {} if item.get("codegenPath") else {}
            read_paths = read_order_repo_paths(repo_root, story_root, item["codegenPath"]) if item.get("codegenPath") else []
            body = render_api_body(
                story_id=story_id, story_repo_path=story_path, spec_sha=new_sha,
                service=item["service"], codegen={**codegen, "apiId": item["apiId"]},
                read_order_paths=read_paths, rework_of=number,
            )
            title = f"[rework] {item['apiId']}: {codegen.get('operationId', '')} (spec changed after #{number} closed)"
            new_number = tracker.create_issue(title, body, rework_labels(item["service"], item["apiId"]))
            checksum = ist.body_checksum(body)
            ist.append_log(story_root, {"action": "create", "dryRun": False, "issueNumber": new_number,
                                        "apiId": item["apiId"], "specSha": new_sha,
                                        "bodyChecksum": checksum, "reworkOf": number})
            if item["kind"] == "api":
                svc_state["apis"][item["apiId"]].update({
                    "state": "closed", "specSha": new_sha, "reworkIssue": new_number,
                })
            results.append(f"  + #{new_number} rework of closed #{number} ({item['apiId']})")
            continue

    # a service whose issues could not all be re-pinned is out-of-sync;
    # one that synced fully returns to exported
    for item in items:
        svc_state = state["services"][item["service"]]
        if svc_state.get("status") in ("exported", "out-of-sync"):
            svc_state["status"] = "out-of-sync" if item["service"] in stale_services else "exported"

    state["specSha"] = new_sha
    ist.save_state(story_root, state)
    return results


def print_dry_run(items: list[dict], new_sha: str) -> None:
    print(f"Sync plan -> {new_sha[:7]}  [DRY-RUN -- pass --live to execute]\n")
    if not items:
        print("all exported issues are in sync -- nothing to do")
        return
    action_desc = {
        "update-body": "re-pin body SHA + comment",
        "comment-only": "comment + label spec-updated (work in progress -- body untouched)",
        "report-diverged": "comment + label spec-updated (body DIVERGED -- reconcile manually)",
        "report-missing": "comment + label spec-updated (spec files MISSING at HEAD -- reconcile manually)",
        "skip-notified": "nothing (already notified for this SHA)",
        "rework": "create new type:rework issue referencing the closed one",
    }
    for item in items:
        print(f"  #{item['issue']} {item['apiId']} [{item['service']}]: {action_desc[item['action']]}")
        for f in item["changedFiles"]:
            print(f"      changed: {f}")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--story", required=True, type=Path)
    parser.add_argument("--live", action="store_true", help="actually comment/update/create (default: dry-run)")
    args = parser.parse_args()

    story_root = args.story.resolve()
    if not story_root.is_dir():
        parser.error(f"not a directory: {story_root}")
    if not ist.has_state(story_root):
        print("nothing to sync: no .issues/issues-state.json -- run /spec-export-issues first", file=sys.stderr)
        return 1

    manifest = load_yaml(story_root / "manifest.yml") or {}
    state = ist.load_state(story_root)

    try:
        repo_root = find_repo_root(story_root)
    except GitError as exc:
        print(f"precondition failed: {exc}", file=sys.stderr)
        return 1
    dirty = dirty_spec_paths(repo_root, story_root)
    if dirty:
        print("precondition failed: spec package has uncommitted changes -- commit first:\n    "
              + "\n    ".join(dirty), file=sys.stderr)
        return 1
    new_sha = head_sha(repo_root)

    plan = build_sync_plan(story_root, repo_root, manifest, state, new_sha)
    if not plan:
        print(f"all exported issues already in sync with {new_sha[:7]} -- nothing to do")
        return 0

    tracker = get_tracker(state.get("tracker", "github"), state["repo"])
    try:
        tracker.check_access()
    except TrackerError as exc:
        print(f"precondition failed: tracker not reachable: {exc}", file=sys.stderr)
        return 1

    notified = notified_issue_numbers(story_root, new_sha)
    items = [classify(item, tracker, notified) for item in plan]

    if not args.live:
        print_dry_run(items, new_sha)
        return 0

    results = execute(story_root, repo_root, manifest, state, items, new_sha, tracker)
    print(f"synced to {new_sha[:7]}:")
    for line in results:
        print(line)
    print(f"\nrecorded in {ist.state_file(story_root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
