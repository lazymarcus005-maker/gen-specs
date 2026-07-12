#!/usr/bin/env python3
"""Fixture + negative tests for export_issues.py / sync_issues.py.

Runs without pytest (plain asserts), no network: all tracker access goes
through MockTracker. A throwaway git repo is built in a temp dir from a
copy of story-demo-specs.

    python scripts/tests/test_issue_export.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SCRIPTS_DIR.parent
sys.path.insert(0, str(SCRIPTS_DIR))

import export_issues as ex  # noqa: E402
import sync_issues as sy  # noqa: E402
from lib import issues_store as ist  # noqa: E402
from lib.issue_tracker import MockTracker, parse_meta  # noqa: E402
from lib.issues_common import find_repo_root, head_sha  # noqa: E402
from lib.spec_common import load_yaml  # noqa: E402

PASSED = 0


def ok(name: str) -> None:
    global PASSED
    PASSED += 1
    print(f"  PASS {name}")


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, f"git {args} failed: {proc.stderr}"
    return proc.stdout


def make_fixture(tmp: Path) -> Path:
    """Fresh git repo containing a copy of story-demo-specs, committed."""
    repo = tmp / "repo"
    repo.mkdir(parents=True)
    shutil.copytree(REPO_ROOT / "story-demo-specs", repo / "story-demo-specs")
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@test")
    git(repo, "config", "user.name", "test")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "spec package")
    return repo


def snapshot_dir(path: Path) -> dict[str, bytes]:
    if not path.exists():
        return {}
    return {str(p.relative_to(path)): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}


def export_live(story: Path, tracker: MockTracker, service: str = "service-a") -> dict:
    """Drive the same code path main() uses for --live --service."""
    repo_root = find_repo_root(story)
    manifest = load_yaml(story / "manifest.yml") or {}
    _, sha = ex.check_preconditions(story, manifest, service)
    state = ist.load_state(story) if ist.has_state(story) else ist.init_state(manifest["storyId"], "github", tracker.repo, sha)
    plan = ex.build_plan(story, repo_root, manifest, sha, service)
    ex.resolve_actions(plan, state, tracker, sha)
    for entry in plan:
        if not entry.get("skipped"):
            ex.export_service(story, repo_root, manifest, entry, sha, tracker, state)
    return ist.load_state(story)


def sync_live(story: Path, tracker: MockTracker) -> tuple[list[dict], list[str]]:
    repo_root = find_repo_root(story)
    manifest = load_yaml(story / "manifest.yml") or {}
    state = ist.load_state(story)
    new_sha = head_sha(repo_root)
    plan = sy.build_sync_plan(story, repo_root, manifest, state, new_sha)
    notified = sy.notified_issue_numbers(story, new_sha)
    items = [sy.classify(i, tracker, notified) for i in plan]
    results = sy.execute(story, repo_root, manifest, state, items, new_sha, tracker) if items else []
    return items, results


# ---------------------------------------------------------------------------

def test_precondition_dirty_tree(tmp: Path) -> None:
    repo = make_fixture(tmp / "dirty")
    story = repo / "story-demo-specs"
    (story / "requirements.yml").write_text("[]\n", encoding="utf-8")
    manifest = load_yaml(story / "manifest.yml")
    try:
        ex.check_preconditions(story, manifest, None)
        raise AssertionError("expected PreconditionError for dirty tree")
    except ex.PreconditionError as e:
        assert "uncommitted" in str(e)
    ok("dirty working tree blocks export")


def test_precondition_not_ready(tmp: Path) -> None:
    repo = make_fixture(tmp / "notready")
    story = repo / "story-demo-specs"
    manifest = load_yaml(story / "manifest.yml")
    manifest["status"] = "blocked"
    manifest["services"][0]["status"] = "blocked"
    try:
        ex.check_preconditions(story, manifest, None)
        raise AssertionError("expected PreconditionError for non-codegen-ready story")
    except ex.PreconditionError as e:
        assert "codegen-ready" in str(e)
    try:
        ex.check_preconditions(story, manifest, "service-a")
        raise AssertionError("expected PreconditionError for blocked service")
    except ex.PreconditionError as e:
        assert "only 'ready'" in str(e)
    ok("non-ready story/service blocks export")


def test_dry_run_cli_no_side_effects(tmp: Path) -> None:
    repo = make_fixture(tmp / "dryrun")
    story = repo / "story-demo-specs"
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "export_issues.py"), "--story", str(story), "--repo", "mock/repo"],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stderr
    assert "DRY-RUN" in proc.stdout
    assert "[scaffold] service-a" in proc.stdout
    assert "[api] API-INS-001" in proc.stdout
    assert not (story / ".issues").exists(), "dry-run must not write .issues/"
    ok("dry-run CLI shows plan, writes nothing")


def test_live_requires_service(tmp: Path) -> None:
    repo = make_fixture(tmp / "liveguard")
    story = repo / "story-demo-specs"
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "export_issues.py"), "--story", str(story), "--repo", "mock/repo", "--live"],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert proc.returncode == 1
    assert "--live requires --service" in proc.stderr
    ok("--live without --service is refused")


def test_live_export_and_idempotency(tmp: Path) -> None:
    repo = make_fixture(tmp / "live")
    story = repo / "story-demo-specs"
    tracker = MockTracker()
    state_before = snapshot_dir(story / ".state")

    state = export_live(story, tracker)

    assert len(tracker.issues) == 2, f"expected scaffold + 1 api, got {len(tracker.issues)}"
    scaffold = tracker.issues[1]
    api = tracker.issues[2]
    assert "[scaffold] service-a" in scaffold["title"]
    assert "type:scaffold" in scaffold["labels"] and "spec-gen" in scaffold["labels"]
    assert "[api] API-INS-001: GetInsurancePoliciesV1" == api["title"]
    assert "apiId:API-INS-001" in api["labels"] and "type:api" in api["labels"]
    assert "Blocked by:** #1" in api["body"]
    assert "ICustomerService" in scaffold["body"] and "IInsurancePlatformService" in scaffold["body"]
    # pointer, not copy: body must reference files, never paste spec content
    assert "citizenId" not in api["body"] or "route" not in api["body"]
    meta = parse_meta(api["body"])
    assert meta and meta["apiId"] == "API-INS-001" and meta["storyId"] == "STORY-1234"

    svc = state["services"]["service-a"]
    assert svc["status"] == "exported" and svc["scaffoldIssue"] == 1
    assert svc["apis"]["API-INS-001"]["issue"] == 2

    log_lines = [json.loads(l) for l in ist.log_file(story).read_text(encoding="utf-8").splitlines()]
    assert len(log_lines) == 2 and all(l["dryRun"] is False and l["action"] == "create" for l in log_lines)
    assert snapshot_dir(story / ".state") == state_before, ".state/ must never be touched"

    # re-run: no duplicates, no new external actions
    before = len(tracker.calls)
    state2 = export_live(story, tracker)
    assert len(tracker.issues) == 2, "idempotent re-run must not create duplicates"
    assert not any(c[0] == "create_issue" for c in tracker.calls[before:])
    assert state2["services"]["service-a"]["apis"]["API-INS-001"]["issue"] == 2
    ok("live export creates scaffold+api once; re-run is idempotent")


def test_idempotency_via_meta_when_state_lost(tmp: Path) -> None:
    repo = make_fixture(tmp / "metalost")
    story = repo / "story-demo-specs"
    tracker = MockTracker()
    export_live(story, tracker)
    shutil.rmtree(story / ".issues")  # lose local state -- tracker meta is the fallback

    state = export_live(story, tracker)
    assert len(tracker.issues) == 2, "meta-line fallback must prevent duplicates"
    assert state["services"]["service-a"]["apis"]["API-INS-001"]["issue"] == 2
    ok("spec-issue-meta fallback prevents duplicates after .issues/ loss")


def commit_spec_change(repo: Path, story: Path) -> None:
    spec = story / "services" / "service-a" / "apis" / "api-ins-001" / "spec.md"
    spec.write_text(spec.read_text(encoding="utf-8") + "\n<!-- rev2 -->\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "spec change")


def test_sync_updates_only_affected(tmp: Path) -> None:
    repo = make_fixture(tmp / "sync")
    story = repo / "story-demo-specs"
    tracker = MockTracker()
    export_live(story, tracker)
    old_sha = ist.load_state(story)["specSha"]

    # no change committed -> nothing to sync
    items, _ = sync_live(story, tracker)
    assert items == [], "no spec change -> no sync actions"

    commit_spec_change(repo, story)
    items, results = sync_live(story, tracker)
    assert len(items) == 1 and items[0]["apiId"] == "API-INS-001", "only the affected API, scaffold untouched"
    assert items[0]["action"] == "update-body"
    new_sha = head_sha(repo)
    api = tracker.issues[2]
    assert new_sha in api["body"] and old_sha not in api["body"], "body re-pinned to new SHA"
    assert len(api["comments"]) == 1 and "spec updated" in api["comments"][0]
    assert "spec.md" in api["comments"][0]
    assert tracker.issues[1]["comments"] == [], "scaffold issue must not be touched"
    state = ist.load_state(story)
    assert state["services"]["service-a"]["apis"]["API-INS-001"]["specSha"] == new_sha
    assert state["services"]["service-a"]["status"] == "exported", "fully synced service stays exported"

    # fully synced -> re-running sync is a no-op
    items2, _ = sync_live(story, tracker)
    assert items2 == [] and len(tracker.issues[2]["comments"]) == 1
    ok("sync re-pins only the affected issue, others untouched, re-run is no-op")


def test_sync_handles_removed_api(tmp: Path) -> None:
    repo = make_fixture(tmp / "removed")
    story = repo / "story-demo-specs"
    tracker = MockTracker()
    export_live(story, tracker)
    body_before = tracker.issues[2]["body"]

    shutil.rmtree(story / "services" / "service-a" / "apis" / "api-ins-001")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "remove api")

    items, results = sync_live(story, tracker)
    missing = [i for i in items if i["apiId"] == "API-INS-001"]
    assert missing and missing[0]["action"] == "report-missing"
    assert tracker.issues[2]["body"] == body_before, "missing-spec issue must not be rewritten"
    assert any("no longer exist" in c for c in tracker.issues[2]["comments"])
    assert "spec-updated" in tracker.issues[2]["labels"]
    ok("removed API spec -> notify, never crash or rewrite")


def test_sync_respects_work_in_progress(tmp: Path) -> None:
    repo = make_fixture(tmp / "wip")
    story = repo / "story-demo-specs"
    tracker = MockTracker()
    export_live(story, tracker)
    tracker.issues[2]["comments"].append("agent: starting work")  # someone is on it
    body_before = tracker.issues[2]["body"]

    commit_spec_change(repo, story)
    items, _ = sync_live(story, tracker)
    assert items[0]["action"] == "comment-only"
    assert tracker.issues[2]["body"] == body_before, "body must not be overwritten"
    assert "spec-updated" in tracker.issues[2]["labels"]
    assert any("spec updated" in c for c in tracker.issues[2]["comments"])
    assert ist.load_state(story)["services"]["service-a"]["status"] == "out-of-sync"

    # re-running sync must NOT post the same notification again
    comments_before = len(tracker.issues[2]["comments"])
    items2, _ = sync_live(story, tracker)
    assert items2[0]["action"] == "skip-notified"
    assert len(tracker.issues[2]["comments"]) == comments_before, "sync must be notification-idempotent"
    ok("in-progress issue gets comment+label once, body untouched, no re-notify")


def test_sync_reports_diverged_body(tmp: Path) -> None:
    repo = make_fixture(tmp / "diverged")
    story = repo / "story-demo-specs"
    tracker = MockTracker()
    export_live(story, tracker)
    tracker.issues[2]["body"] += "\nuser edit on tracker\n"  # diverged
    body_before = tracker.issues[2]["body"]

    commit_spec_change(repo, story)
    items, results = sync_live(story, tracker)
    assert items[0]["action"] == "report-diverged"
    assert tracker.issues[2]["body"] == body_before, "diverged body must never be overwritten"
    assert any("DIVERGED" in r for r in results)
    assert "spec-updated" in tracker.issues[2]["labels"]
    assert ist.load_state(story)["services"]["service-a"]["status"] == "out-of-sync"
    ok("diverged body is reported, never silently overwritten")


def test_sync_creates_rework_for_closed(tmp: Path) -> None:
    repo = make_fixture(tmp / "rework")
    story = repo / "story-demo-specs"
    tracker = MockTracker()
    export_live(story, tracker)
    tracker.issues[2]["state"] = "closed"  # code merged

    commit_spec_change(repo, story)
    items, _ = sync_live(story, tracker)
    assert items[0]["action"] == "rework"
    assert len(tracker.issues) == 3, "a new rework issue must exist"
    rework = tracker.issues[3]
    assert "type:rework" in rework["labels"]
    assert "#2" in rework["body"], "rework must reference the closed issue"
    assert tracker.issues[2]["state"] == "closed" and tracker.issues[2]["body"], "script never closes/reopens issues"
    state = ist.load_state(story)
    assert state["services"]["service-a"]["apis"]["API-INS-001"]["reworkIssue"] == 3
    ok("closed issue gets a type:rework successor")


def test_issues_dir_is_disposable(tmp: Path) -> None:
    repo = make_fixture(tmp / "disposable")
    story = repo / "story-demo-specs"
    tracker = MockTracker()
    state_before = snapshot_dir(story / ".state")
    export_live(story, tracker)
    shutil.rmtree(story / ".issues")
    # original pipeline artifacts untouched and still schema-valid
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "validate_schema.py"), "--story", str(story)],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert snapshot_dir(story / ".state") == state_before, ".state/ must be byte-identical"
    ok(".issues/ can be deleted without breaking the original pipeline")


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    tmp = Path(tempfile.mkdtemp(prefix="issue-export-tests-"))
    print(f"running {len(tests)} tests in {tmp}")
    failed = 0
    for test in tests:
        try:
            test(tmp)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            import traceback
            print(f"  FAIL {test.__name__}: {exc}")
            traceback.print_exc()
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{PASSED} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
