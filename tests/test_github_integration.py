import httpx
import pytest

from backend.app.integrations import github


def response(url: str, payload: object, status: int = 200) -> httpx.Response:
    return httpx.Response(
        status,
        json=payload,
        request=httpx.Request("GET", url),
    )


def test_repository_pull_request_and_evidence_shapes(monkeypatch):
    head = "a" * 40
    runs_path = (
        f"/repos/example/project/actions/runs?head_sha={head}&per_page=100"
    )
    payloads = {
        "/repos/example/project": {
            "id": 101,
            "full_name": "example/project",
            "html_url": "https://github.com/example/project",
            "default_branch": "main",
        },
        "/repos/example/project/collaborators?affiliation=all&per_page=100": [
            {"id": 1, "login": "drew"},
            {"id": 2, "login": "alice"},
        ],
        "/repos/example/project/branches/main/protection": {
            "required_status_checks": {
                "contexts": ["legacy-ci"],
                "checks": [{"context": "test"}],
            }
        },
        "/repos/example/project/branches?per_page=100": [
            {
                "name": "main",
                "protected": True,
                "commit": {"sha": "b" * 40},
            },
            {
                "name": "codex/branch-picker",
                "protected": False,
                "commit": {"sha": head},
            },
        ],
        "/repos/example/project/pulls/7": {
            "id": 700,
            "html_url": "https://github.com/example/project/pull/7",
            "title": "PRO-1: Build review handoff",
            "body": "Verification evidence is attached.",
            "state": "open",
            "draft": False,
            "merged": False,
            "merged_at": None,
            "merge_commit_sha": None,
            "user": {"id": 1, "login": "drew"},
            "head": {
                "ref": "feat/review",
                "sha": head,
                "repo": {"id": 101},
            },
            "base": {"ref": "main", "repo": {"id": 101}},
        },
        runs_path: {"workflow_runs": [{"id": 900, "head_sha": head}]},
        "/repos/example/project/actions/runs/900/jobs?per_page=100": {
            "jobs": [
                {
                    "name": "test",
                    "status": "completed",
                    "conclusion": "success",
                    "html_url": "https://github.com/example/project/actions/1",
                }
            ]
        },
        f"/repos/example/project/commits/{head}/status": {
            "statuses": [
                {
                    "context": "legacy-ci",
                    "state": "success",
                    "target_url": "https://github.com/example/project/status/1",
                }
            ]
        },
        "/repos/example/project/pulls/7/reviews?per_page=100": [
            {
                "user": {"id": 2, "login": "alice"},
                "state": "APPROVED",
                "commit_id": head,
                "submitted_at": "2026-09-11T08:00:00Z",
                "html_url": (
                    "https://github.com/example/project/pull/7#review-1"
                ),
            }
        ],
    }

    def get(url, **kwargs):
        path = url.removeprefix(github.GITHUB_API_URL)
        return response(url, payloads[path])

    monkeypatch.setattr(github.httpx, "get", get)
    inspection = github.inspect_repository("github-token", "example/project")
    assert inspection["repository"]["required_checks"] == ["legacy-ci", "test"]
    assert inspection["repository"]["required_checks_known"] is True
    assert [item["login"] for item in inspection["collaborators"]] == [
        "drew",
        "alice",
    ]
    branches = github.list_branches("github-token", "example/project", "main")
    assert branches == [
        {
            "name": "main",
            "sha": "b" * 40,
            "protected": True,
            "default": True,
        },
        {
            "name": "codex/branch-picker",
            "sha": head,
            "protected": False,
            "default": False,
        },
    ]
    pull = github.pull_request("github-token", "example/project", 7)
    assert pull["head_branch"] == "feat/review"
    evidence = github.pull_request_evidence(
        "github-token", "example/project", 7, head
    )
    assert {check["name"] for check in evidence["checks"]} == {
        "legacy-ci",
        "test",
    }
    assert evidence["reviews"][0]["login"] == "alice"


def test_repository_inspection_rejects_untrusted_urls(monkeypatch):
    payloads = [
        {
            "id": 101,
            "full_name": "example/project",
            "html_url": "https://evil.example/project",
            "default_branch": "main",
        },
        [],
        None,
    ]

    def get(url, **kwargs):
        return response(url, payloads.pop(0), 404 if payloads == [] else 200)

    monkeypatch.setattr(github.httpx, "get", get)
    with pytest.raises(github.GitHubAPIError):
        github.inspect_repository("github-token", "example/project")


def test_repository_without_branch_protection_still_connects(monkeypatch):
    calls = 0

    def get(url, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return response(
                url,
                {
                    "id": 101,
                    "full_name": "example/project",
                    "html_url": "https://github.com/example/project",
                    "default_branch": "main",
                },
            )
        if calls == 2:
            return response(url, [{"id": 1, "login": "drew"}])
        return response(url, {"message": "Feature unavailable"}, 403)

    monkeypatch.setattr(github.httpx, "get", get)
    inspection = github.inspect_repository("github-token", "example/project")
    assert inspection["repository"]["required_checks"] == []
    assert inspection["repository"]["required_checks_known"] is False


def test_repository_rejects_malformed_required_checks(monkeypatch):
    payloads = [
        {
            "id": 101,
            "full_name": "example/project",
            "html_url": "https://github.com/example/project",
            "default_branch": "main",
        },
        [{"id": 1, "login": "drew"}],
        {"required_status_checks": {"contexts": [7], "checks": []}},
    ]

    def get(url, **kwargs):
        return response(url, payloads.pop(0))

    monkeypatch.setattr(github.httpx, "get", get)
    with pytest.raises(github.GitHubAPIError):
        github.inspect_repository("github-token", "example/project")
