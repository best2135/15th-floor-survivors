from uuid import UUID

from sqlmodel import Session

from backend.app.core.db import engine
from backend.app.integrations.linear import LinearUncertainError
from backend.app.models import ContextRevision, TaskClaim, WorkSession
from tests.scenarios import ready_claims


def test_review_handoff_rejects_superseded_session(monkeypatch):
    scenario = ready_claims(monkeypatch)
    agents = scenario.agents
    claims = scenario.claims
    claim_id = UUID(claims["Drew"]["id"])
    with Session(engine) as database:
        claim = database.get(TaskClaim, claim_id)
        assert claim is not None
        work_session = database.get(WorkSession, claim.work_session_id)
        assert work_session is not None
        work_session.superseded = True
        database.add(work_session)
        database.commit()

    response = agents["Drew"].post(
        f"/api/agent/claims/{claim_id}/review-handoff",
        json={"pull_number": 7, "verification_evidence": ["pytest passed"]},
    )

    assert response.status_code == 409
    assert (
        response.json()["detail"] == "This work session has been superseded."
    )


def test_review_handoff_merge_evidence_and_policy(monkeypatch):
    from backend.app import review_handoffs as reviews
    from backend.app.api.routes import github

    monkeypatch.setattr(reviews, "delete_branch", lambda *_args: None)

    scenario = ready_claims(monkeypatch)
    human = scenario.coordinator
    alice = scenario.teammate
    agents = scenario.agents
    claims = scenario.claims
    members = human.get("/api/workspace").json()["members"]
    drew = next(member for member in members if member["name"] == "Drew")
    alice_member = next(
        member for member in members if member["name"] == "Alice"
    )
    inspection = {
        "repository": {
            "id": "101",
            "name": "example/project",
            "url": "https://github.com/example/project",
            "default_branch": "main",
            "required_checks": ["test"],
            "required_checks_known": True,
        },
        "collaborators": [
            {"id": "1", "login": "drew"},
            {"id": "2", "login": "alice"},
        ],
    }
    monkeypatch.setattr(github, "inspect_repository", lambda *args: inspection)
    monkeypatch.setattr(
        reviews, "inspect_repository", lambda *args: inspection
    )
    connection = {
        "token": "github_pat_test_token_with_enough_characters",
        "repository": "example/project",
        "mappings": [
            {"member_id": drew["id"], "github_user_id": "1"},
            {"member_id": alice_member["id"], "github_user_id": "2"},
        ],
    }
    assert (
        alice.post("/api/github/connection", json=connection).status_code
        == 403
    )
    connected = human.post("/api/github/connection", json=connection)
    assert connected.status_code == 200, connected.text
    assert connected.json()["repository"]["name"] == "example/project"
    assert "token" not in str(human.get("/api/github/connection").json())

    pull_state = {
        "id": "700",
        "number": 7,
        "url": "https://github.com/example/project/pull/7",
        "title": "PRO-1: Build task reports",
        "body": "Implements the approved task.",
        "state": "open",
        "draft": False,
        "merged": False,
        "merged_at": None,
        "merge_commit_sha": None,
        "author_id": "1",
        "author_login": "drew",
        "head_branch": claims["Drew"]["branch"],
        "head_sha": "a" * 40,
        "head_repository_id": "101",
        "base_branch": "main",
        "base_repository_id": "101",
    }
    monkeypatch.setattr(reviews, "pull_request", lambda *args: pull_state)
    handoff_input = {
        "pull_number": 7,
        "verification_evidence": ["pytest: 25 passed", "npm test: 5 passed"],
    }
    assert (
        agents["Alice"]
        .post(
            f"/api/agent/claims/{claims['Drew']['id']}/review-handoff",
            json=handoff_input,
        )
        .status_code
        == 404
    )
    pull_state["base_repository_id"] = "999"
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{claims['Drew']['id']}/review-handoff",
            json=handoff_input,
        )
        .status_code
        == 409
    )
    pull_state["base_repository_id"] = "101"
    pull_state["title"] = "PRO-10: Unrelated work"
    pull_state["body"] = "No task reference."
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{claims['Drew']['id']}/review-handoff",
            json=handoff_input,
        )
        .status_code
        == 409
    )
    pull_state["title"] = "PRO-1: Build task reports"
    pull_state["body"] = "Implements PRO-1."
    protected = agents["Drew"].post(
        f"/api/agent/claims/{claims['Drew']['id']}/review-handoff",
        json={**handoff_input, "member_id": alice_member["id"]},
    )
    assert protected.status_code == 422
    submitted = agents["Drew"].post(
        f"/api/agent/claims/{claims['Drew']['id']}/review-handoff",
        json=handoff_input,
    )
    assert submitted.status_code == 201, submitted.text
    handoff = submitted.json()
    assert handoff["status"] == "awaiting_review"
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{claims['Drew']['id']}/review-handoff",
            json=handoff_input,
        )
        .status_code
        == 200
    )
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{claims['Drew']['id']}/review-handoff",
            json={
                **handoff_input,
                "verification_evidence": ["Different evidence"],
            },
        )
        .status_code
        == 409
    )
    detail = human.get(f"/api/tasks/{claims['Drew']['task']['id']}").json()
    assert detail["handoff"]["id"] == handoff["id"]
    assert detail["claim"] is None

    evidence = {
        "checks": [
            {
                "name": "test",
                "status": "completed",
                "conclusion": "success",
                "url": "https://github.com/example/project/actions/1",
            }
        ],
        "reviews": [
            {
                "user_id": "2",
                "login": "alice",
                "state": "APPROVED",
                "commit_id": "a" * 40,
                "submitted_at": "2026-09-11T08:00:00Z",
                "url": "https://github.com/example/project/pull/7#review-1",
            }
        ],
    }
    monkeypatch.setattr(
        reviews, "pull_request_evidence", lambda *args: evidence
    )
    refreshed = human.post(f"/api/review-handoffs/{handoff['id']}/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["policy_status"] == "pending"
    assert refreshed.json()["policy_violations"] == []

    pull_state["state"] = "closed"
    closed = human.post(f"/api/review-handoffs/{handoff['id']}/refresh")
    assert closed.json()["policy_violations"] == [
        "Pull request closed without merge."
    ]

    pull_state.update(
        merged=True,
        state="closed",
        merged_at="not-a-date",
        merge_commit_sha="b" * 40,
    )
    assert (
        human.post(f"/api/review-handoffs/{handoff['id']}/refresh").status_code
        == 503
    )
    pull_state["merged_at"] = "2026-09-11T09:00:00Z"
    completed = []
    monkeypatch.setattr(
        reviews,
        "complete_issue",
        lambda api_key, issue_id: completed.append(issue_id),
    )
    merged = human.post(f"/api/review-handoffs/{handoff['id']}/refresh")
    assert merged.status_code == 200
    assert merged.json()["status"] == "merged"
    assert merged.json()["policy_status"] == "compliant"
    assert merged.json()["linear_sync_state"] == "synced"
    assert completed == ["linear-reports-api"]
    merged_lease = next(
        lease
        for lease in human.get("/api/branch-leases").json()
        if lease["plan_item_id"] == claims["Drew"]["task"]["id"]
    )
    assert merged_lease["status"] == "merged"
    assert merged_lease["closed_at"] == "2026-09-11T09:00:00Z"

    alice_pull = {
        **pull_state,
        "id": "700",
        "number": 8,
        "url": "https://github.com/example/project/pull/8",
        "title": "PRO-2: Show task reports",
        "body": "Implements PRO-2.",
        "state": "open",
        "merged": False,
        "merged_at": None,
        "merge_commit_sha": None,
        "author_id": "2",
        "author_login": "alice",
        "head_branch": claims["Alice"]["branch"],
        "head_sha": "c" * 40,
    }
    monkeypatch.setattr(reviews, "pull_request", lambda *args: alice_pull)
    duplicate = agents["Alice"].post(
        f"/api/agent/claims/{claims['Alice']['id']}/review-handoff",
        json={"pull_number": 8, "verification_evidence": ["pytest passed"]},
    )
    assert duplicate.status_code == 409
    alice_pull["id"] = "701"
    second = agents["Alice"].post(
        f"/api/agent/claims/{claims['Alice']['id']}/review-handoff",
        json={"pull_number": 8, "verification_evidence": ["pytest passed"]},
    )
    assert second.status_code == 201, second.text
    second_handoff = second.json()
    alice_pull.update(
        state="closed",
        merged=True,
        merged_at="2026-09-11T09:30:00Z",
        merge_commit_sha="d" * 40,
        head_sha="e" * 40,
    )
    inspection["repository"]["required_checks_known"] = False
    with Session(engine) as database:
        context = database.get(
            ContextRevision,
            UUID(claims["Alice"]["context"]["id"]),
        )
        assert context is not None
        context.valid = False
        database.add(context)
        database.commit()
    monkeypatch.setattr(
        reviews,
        "pull_request_evidence",
        lambda *args: {
            "checks": [
                {
                    "name": "test",
                    "status": "completed",
                    "conclusion": "failure",
                    "url": None,
                }
            ],
            "reviews": [],
        },
    )
    attempts = 0

    def uncertain_then_complete(api_key, issue_id):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise LinearUncertainError("Linear did not confirm completion.")

    monkeypatch.setattr(reviews, "complete_issue", uncertain_then_complete)
    violated = human.post(
        f"/api/review-handoffs/{second_handoff['id']}/refresh"
    )
    assert violated.json()["status"] == "merged"
    assert violated.json()["policy_status"] == "violation"
    assert violated.json()["linear_sync_state"] == "uncertain"
    assert len(violated.json()["policy_violations"]) == 5
    retried = human.post(
        f"/api/review-handoffs/{second_handoff['id']}/refresh"
    )
    assert retried.json()["linear_sync_state"] == "synced"
    assert attempts == 2
