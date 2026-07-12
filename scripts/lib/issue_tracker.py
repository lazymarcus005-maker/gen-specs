"""Issue tracker adapters for the Git Issue Export feature.

Design rule (feature-work-git-issue.md section 8): the exporter never
talks to `gh` / GitLab API directly -- everything goes through the
Tracker interface below, so GitLab can be added later as a sibling
adapter and tests can inject MockTracker without any network access.

Every Tracker method that mutates the remote tracker corresponds to
exactly one append_log record written by the caller -- adapters
themselves do not log (they don't know the story root or dryRun flag).
"""
from __future__ import annotations

import json
import re
import subprocess

META_MARKER = "spec-issue-meta"
META_RE = re.compile(r"<!--\s*spec-issue-meta:\s*(\{.*?\})\s*-->", re.DOTALL)

MANAGED_LABEL = "spec-gen"


class TrackerError(Exception):
    pass


def render_meta(story_id: str, api_id: str, spec_sha: str) -> str:
    """Machine-readable key line every issue body must end with -- this is
    what sync uses to match Issue <-> API. No template may omit it."""
    payload = json.dumps(
        {"storyId": story_id, "apiId": api_id, "specSha": spec_sha},
        ensure_ascii=False, separators=(",", ":"),
    )
    return f"<!-- {META_MARKER}: {payload} -->"


def parse_meta(body: str) -> dict | None:
    m = META_RE.search(body or "")
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


class Tracker:
    """Adapter interface. All methods raise TrackerError on failure."""

    name = "abstract"

    def check_access(self) -> None:
        """Raise TrackerError if auth or the target repo is unreachable."""
        raise NotImplementedError

    def ensure_labels(self, labels: list[str]) -> None:
        raise NotImplementedError

    def list_managed_issues(self) -> list[dict]:
        """All issues (open+closed) carrying the managed label, as
        {number, state, body, title, labels}. Used for idempotency lookup."""
        raise NotImplementedError

    def get_issue(self, number: int) -> dict:
        """{number, state, body, title, labels, commentCount}"""
        raise NotImplementedError

    def create_issue(self, title: str, body: str, labels: list[str]) -> int:
        raise NotImplementedError

    def update_body(self, number: int, body: str) -> None:
        raise NotImplementedError

    def comment(self, number: int, text: str) -> None:
        raise NotImplementedError

    def add_labels(self, number: int, labels: list[str]) -> None:
        raise NotImplementedError

    # Deliberately NO close_issue(): the exporter never closes issues --
    # deciding work is done belongs to humans/CI (safety rule, section 7).


class GitHubTracker(Tracker):
    """GitHub adapter via the `gh` CLI."""

    name = "github"

    def __init__(self, repo: str):
        self.repo = repo

    def _gh(self, *args: str, input_text: str | None = None) -> str:
        cmd = ["gh", *args]
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8",
                input=input_text, timeout=120,
            )
        except FileNotFoundError as exc:
            raise TrackerError("`gh` CLI not found on PATH") from exc
        except subprocess.TimeoutExpired as exc:
            raise TrackerError(f"`gh` timed out: {' '.join(cmd)}") from exc
        if proc.returncode != 0:
            raise TrackerError(f"gh failed ({' '.join(args[:3])}...): {proc.stderr.strip()}")
        return proc.stdout

    def check_access(self) -> None:
        self._gh("auth", "status")
        self._gh("repo", "view", self.repo, "--json", "name")

    def ensure_labels(self, labels: list[str]) -> None:
        existing = {
            l["name"]
            for l in json.loads(self._gh("label", "list", "--repo", self.repo, "--json", "name", "--limit", "500"))
        }
        for label in labels:
            if label not in existing:
                self._gh("label", "create", label, "--repo", self.repo, "--force")

    def list_managed_issues(self) -> list[dict]:
        out = self._gh(
            "issue", "list", "--repo", self.repo, "--label", MANAGED_LABEL,
            "--state", "all", "--limit", "500",
            "--json", "number,state,body,title,labels",
        )
        issues = json.loads(out)
        for issue in issues:
            issue["state"] = issue["state"].lower()
            issue["labels"] = [l["name"] for l in issue.get("labels", [])]
        return issues

    def get_issue(self, number: int) -> dict:
        out = self._gh(
            "issue", "view", str(number), "--repo", self.repo,
            "--json", "number,state,body,title,labels,comments",
        )
        data = json.loads(out)
        return {
            "number": data["number"],
            "state": data["state"].lower(),
            "body": data.get("body") or "",
            "title": data.get("title") or "",
            "labels": [l["name"] for l in data.get("labels", [])],
            "commentCount": len(data.get("comments") or []),
        }

    def create_issue(self, title: str, body: str, labels: list[str]) -> int:
        self.ensure_labels(labels)
        args = ["issue", "create", "--repo", self.repo, "--title", title, "--body-file", "-"]
        for label in labels:
            args += ["--label", label]
        out = self._gh(*args, input_text=body)
        m = re.search(r"/issues/(\d+)", out)
        if not m:
            raise TrackerError(f"could not parse issue number from gh output: {out.strip()}")
        return int(m.group(1))

    def update_body(self, number: int, body: str) -> None:
        self._gh("issue", "edit", str(number), "--repo", self.repo, "--body-file", "-", input_text=body)

    def comment(self, number: int, text: str) -> None:
        self._gh("issue", "comment", str(number), "--repo", self.repo, "--body-file", "-", input_text=text)

    def add_labels(self, number: int, labels: list[str]) -> None:
        self.ensure_labels(labels)
        args = ["issue", "edit", str(number), "--repo", self.repo]
        for label in labels:
            args += ["--add-label", label]
        self._gh(*args)


class MockTracker(Tracker):
    """In-memory tracker for tests. Mirrors GitHubTracker semantics."""

    name = "mock"

    def __init__(self, repo: str = "mock/repo"):
        self.repo = repo
        self.issues: dict[int, dict] = {}
        self._next = 1
        self.calls: list[tuple] = []

    def check_access(self) -> None:
        self.calls.append(("check_access",))

    def ensure_labels(self, labels: list[str]) -> None:
        self.calls.append(("ensure_labels", tuple(labels)))

    def list_managed_issues(self) -> list[dict]:
        return [
            {k: (list(v) if k in ("labels",) else v) for k, v in issue.items() if k != "comments"}
            for issue in self.issues.values()
            if MANAGED_LABEL in issue["labels"]
        ]

    def get_issue(self, number: int) -> dict:
        issue = self.issues[number]
        return {
            "number": number,
            "state": issue["state"],
            "body": issue["body"],
            "title": issue["title"],
            "labels": list(issue["labels"]),
            "commentCount": len(issue["comments"]),
        }

    def create_issue(self, title: str, body: str, labels: list[str]) -> int:
        number = self._next
        self._next += 1
        self.issues[number] = {
            "number": number, "state": "open", "title": title,
            "body": body, "labels": list(labels), "comments": [],
        }
        self.calls.append(("create_issue", number, title))
        return number

    def update_body(self, number: int, body: str) -> None:
        self.issues[number]["body"] = body
        self.calls.append(("update_body", number))

    def comment(self, number: int, text: str) -> None:
        self.issues[number]["comments"].append(text)
        self.calls.append(("comment", number))

    def add_labels(self, number: int, labels: list[str]) -> None:
        for label in labels:
            if label not in self.issues[number]["labels"]:
                self.issues[number]["labels"].append(label)
        self.calls.append(("add_labels", number, tuple(labels)))


def get_tracker(name: str, repo: str) -> Tracker:
    if name == "github":
        return GitHubTracker(repo)
    if name == "gitlab":
        raise TrackerError("gitlab tracker not implemented yet -- github only for now")
    if name == "mock":
        return MockTracker(repo)
    raise TrackerError(f"unknown tracker: {name}")
