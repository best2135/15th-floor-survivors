from uuid import uuid4

from tests.scenarios import ready_claims


def test_reports_overlap_decisions_and_authorization(monkeypatch):
    scenario = ready_claims(monkeypatch)
    human = scenario.coordinator
    alice = scenario.teammate
    agents = scenario.agents
    claims = scenario.claims
    drew_claim = claims["Drew"]
    alice_claim = claims["Alice"]
    progress = {
        "report_key": "progress-1",
        "kind": "progress",
        "summary": "Implemented the report endpoint.",
        "changed_files": ["backend/app/models.py"],
        "contracts": ["GET /shared"],
        "evidence": ["https://github.com/example/repo/actions/1"],
    }
    assert (
        agents["Alice"]
        .post(
            f"/api/agent/claims/{drew_claim['id']}/reports",
            json=progress,
        )
        .status_code
        == 404
    )
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{drew_claim['id']}/reports",
            json={**progress, "member_id": str(uuid4())},
        )
        .status_code
        == 422
    )
    created = agents["Drew"].post(
        f"/api/agent/claims/{drew_claim['id']}/reports", json=progress
    )
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["author"]["name"] == "Drew"
    assert report["freshness"] == "recent"
    assert report["overlaps"][0]["task_id"] == alice_claim["task"]["id"]
    assert report["overlaps"][0]["reasons"] == ["Shared contract: GET /shared"]
    repeated = agents["Drew"].post(
        f"/api/agent/claims/{drew_claim['id']}/reports", json=progress
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == report["id"]
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{drew_claim['id']}/reports",
            json={**progress, "summary": "Different content."},
        )
        .status_code
        == 409
    )
    alice_progress = agents["Alice"].post(
        f"/api/agent/claims/{alice_claim['id']}/reports",
        json={
            "report_key": "progress-1",
            "kind": "progress",
            "summary": "Editing the shared model.",
            "changed_files": ["backend/app/models.py"],
        },
    )
    assert alice_progress.status_code == 201
    assert alice_progress.json()["overlaps"][0]["reasons"] == [
        "Changed file: backend/app/models.py"
    ]
    assert human.get("/api/decisions").json() == []
    local_blocker = agents["Alice"].post(
        f"/api/agent/claims/{alice_claim['id']}/reports",
        json={
            "report_key": "implementation-blocker",
            "kind": "blocker",
            "blocker_kind": "implementation",
            "summary": (
                "The component needs an ordinary implementation choice."
            ),
        },
    )
    assert local_blocker.status_code == 201
    assert human.get("/api/decisions").json() == []
    blocker = {
        "report_key": "contract-blocker",
        "kind": "blocker",
        "blocker_kind": "contract",
        "summary": "The shared response shape must change.",
        "contracts": ["GET /shared"],
        "evidence": ["https://github.com/example/repo/pull/10"],
    }
    blocked = agents["Drew"].post(
        f"/api/agent/claims/{drew_claim['id']}/reports", json=blocker
    )
    assert blocked.status_code == 201, blocked.text
    assert (
        agents["Drew"]
        .post(f"/api/agent/claims/{drew_claim['id']}/reports", json=blocker)
        .status_code
        == 200
    )
    decisions = human.get("/api/decisions").json()
    assert len(decisions) == 1
    decision = decisions[0]
    assert decision["kind"] == "contract"
    assert decision["status"] == "open"
    assert decision["reported_by"]["name"] == "Drew"
    assert {task["id"] for task in decision["affected_tasks"]} == {
        drew_claim["task"]["id"],
        alice_claim["task"]["id"],
    }
    assert (
        agents["Alice"]
        .get(f"/api/agent/claims/{alice_claim['id']}/decisions")
        .json()[0]["id"]
        == decision["id"]
    )
    assert (
        alice.post(
            f"/api/decisions/{decision['id']}/resolve",
            json={"resolution": "Keep the approved response shape."},
        ).status_code
        == 403
    )
    resolved = human.post(
        f"/api/decisions/{decision['id']}/resolve",
        json={"resolution": "Keep the approved response shape."},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_by"]["name"] == "Drew"
    assert (
        human.post(
            f"/api/decisions/{decision['id']}/resolve",
            json={"resolution": "Keep the approved response shape."},
        ).status_code
        == 200
    )
    assert (
        human.post(
            f"/api/decisions/{decision['id']}/resolve",
            json={"resolution": "Use a different response shape."},
        ).status_code
        == 409
    )
    for claim in (drew_claim, alice_claim):
        detail = human.get(f"/api/tasks/{claim['task']['id']}").json()
        assert detail["context"]["valid"] is True
        assert detail["context"]["revision"] == 2
        assert detail["claim"]["acknowledged_context_revision"] is None
        assert detail["reassessment"]["status"] == "approved"
        assert detail["reassessment"]["source"] == "decision"
        assert detail["decisions"][0]["status"] == "resolved"
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{drew_claim['id']}/reports",
            json={
                "report_key": "progress-after-blocker",
                "kind": "progress",
                "summary": "Continuing without reassessment.",
            },
        )
        .status_code
        == 409
    )
