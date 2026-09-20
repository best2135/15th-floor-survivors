from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.core.db import engine
from backend.app.main import app
from tests.scenarios import ready_claims


def test_reconnect_and_retry_safe_reassignment(monkeypatch):
    from backend.app.api.routes import claims as claim_routes
    from backend.app.api.routes import plans, reassignments, reports

    scenario = ready_claims(monkeypatch)
    human = scenario.coordinator
    alice = scenario.teammate
    agents = scenario.agents
    claimed = scenario.claims
    blocker = agents["Drew"].post(
        f"/api/agent/claims/{claimed['Drew']['id']}/reports",
        json={
            "report_key": "reassign-blocker",
            "kind": "blocker",
            "blocker_kind": "scope",
            "summary": "Ownership must change before work continues.",
        },
    )
    assert blocker.status_code == 201
    decision_id = human.get("/api/decisions").json()[0]["id"]

    replacement_token = human.post("/api/agent-credentials").json()["token"]
    replacement = TestClient(
        app,
        headers={
            "Authorization": f"Bearer {replacement_token}",
            "X-Requested-With": "workspace",
        },
    )
    replacement_session = str(uuid4())
    assert (
        replacement.post(
            "/api/agent/work-sessions",
            json={"id": replacement_session, "label": "Reconnected Codex"},
        ).status_code
        == 200
    )
    resumed = replacement.post(
        f"/api/agent/work-sessions/{replacement_session}/resume"
    )
    assert resumed.status_code == 200
    assert resumed.json()["claim"]["id"] == claimed["Drew"]["id"]
    assert resumed.json()["claim"]["context"]["valid"] is False
    assert resumed.json()["decisions"][0]["id"] == decision_id
    assert (
        agents["Drew"]
        .post(
            f"/api/agent/claims/{claimed['Drew']['id']}/reports",
            json={
                "report_key": "old-credential",
                "kind": "progress",
                "summary": "Writing with a revoked credential.",
            },
        )
        .status_code
        == 401
    )

    invitation = human.post(
        "/api/invitations", json={"email": "charlie@example.com"}
    ).json()["token"]
    charlie = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert (
        charlie.post(
            "/api/join",
            json={
                "token": invitation,
                "name": "Charlie",
                "password": "secure member password",
            },
        ).status_code
        == 201
    )
    workspace = human.get("/api/workspace").json()
    members = {member["name"]: member for member in workspace["members"]}
    inspection = {
        "teams": [
            {
                "id": "linear-team-1",
                "name": "Product",
                "members": [
                    {
                        "id": f"linear-{name.lower()}",
                        "name": name,
                        "email": member["email"],
                    }
                    for name, member in members.items()
                ],
            }
        ]
    }
    monkeypatch.setattr(plans, "inspect_workspace", lambda api_key: inspection)
    mappings = [
        {
            "member_id": member["id"],
            "linear_user_id": f"linear-{name.lower()}",
        }
        for name, member in members.items()
    ]
    assert (
        human.post(
            "/api/linear/connection",
            json={
                "api_key": "lin_api_test_key_with_enough_characters",
                "team_id": "linear-team-1",
                "mappings": mappings,
            },
        ).status_code
        == 200
    )
    draft = replacement.post(
        "/api/agent/plans",
        json={
            "submission_key": "draft-reassignment",
            "title": "Draft reassignment",
            "tasks": [
                {
                    "key": "draft-task",
                    "title": "Draft task",
                    "description": "Remain unapproved.",
                    "acceptance_criteria": ["No reassignment is created."],
                    "suggested_owner_member_id": members["Drew"]["id"],
                    "owner_rationale": "Owns the draft.",
                    "context": "Wait for approval.",
                    "contracts": [],
                    "dependencies": [],
                }
            ],
        },
    ).json()["tasks"][0]
    payload = {
        "request_key": "drew-to-charlie",
        "new_owner_member_id": members["Charlie"]["id"],
        "unfinished_work": "Keep Alice's branch for reference; start clean.",
    }
    assert (
        human.post(
            f"/api/tasks/{draft['id']}/reassign", json=payload
        ).status_code
        == 409
    )
    assert (
        alice.post(
            f"/api/tasks/{claimed['Alice']['task']['id']}/reassign",
            json=payload,
        ).status_code
        == 403
    )
    assert (
        human.post(
            f"/api/tasks/{claimed['Alice']['task']['id']}/reassign",
            json={**payload, "member_id": members["Drew"]["id"]},
        ).status_code
        == 422
    )
    assert (
        human.post(
            f"/api/tasks/{claimed['Alice']['task']['id']}/reassign",
            json={**payload, "unfinished_work": "api_key=secret-value-12345"},
        ).status_code
        == 422
    )
    ownership = "linear-alice"
    assignments = 0

    def issue_owner(api_key, issue_id):
        return {"team_id": "linear-team-1", "assignee_id": ownership}

    def uncertain_assignment(api_key, issue_id, assignee_id):
        nonlocal assignments, ownership
        assignments += 1
        ownership = assignee_id
        from backend.app.integrations.linear import LinearUncertainError

        raise LinearUncertainError("Linear did not confirm reassignment.")

    monkeypatch.setattr(reassignments, "issue_owner", issue_owner)
    monkeypatch.setattr(reassignments, "assign_issue", uncertain_assignment)
    report_waiting = Event()
    continue_report = Event()
    original_text = reports.text

    def pause_before_lock(statement):
        if (
            "pg_advisory_xact_lock" in statement
            and not report_waiting.is_set()
        ):
            report_waiting.set()
            assert continue_report.wait(timeout=5)
        return original_text(statement)

    monkeypatch.setattr(reports, "text", pause_before_lock)
    with ThreadPoolExecutor(max_workers=1) as pool:
        late_report = pool.submit(
            agents["Alice"].post,
            f"/api/agent/claims/{claimed['Alice']['id']}/reports",
            json={
                "report_key": "in-flight-progress",
                "kind": "progress",
                "summary": "This write started before reassignment.",
            },
        )
        assert report_waiting.wait(timeout=5)
        started = human.post(
            f"/api/tasks/{claimed['Alice']['task']['id']}/reassign",
            json=payload,
        )
        continue_report.set()
        assert late_report.result(timeout=5).status_code == 404
    assert started.status_code == 201
    reassignment = started.json()
    assert reassignment["state"] == "uncertain"
    assert reassignment["attempts"] == 1
    assert assignments == 1
    task_reports = human.get(
        f"/api/tasks/{claimed['Alice']['task']['id']}"
    ).json()["reports"]
    assert all(
        report["report_key"] != "in-flight-progress" for report in task_reports
    )
    assert (
        agents["Alice"]
        .post(
            f"/api/agent/claims/{claimed['Alice']['id']}/acknowledgments",
            json={"context_revision_id": claimed["Alice"]["context"]["id"]},
        )
        .status_code
        == 404
    )
    assert (
        agents["Alice"]
        .post(
            f"/api/agent/work-sessions/{claimed['Alice']['work_session_id']}/activity",
            json={"summary": "Late activity after reassignment."},
        )
        .status_code
        == 409
    )
    alice_session = next(
        session
        for session in human.get("/api/work-sessions").json()
        if session["member_id"] == members["Alice"]["id"]
    )
    assert alice_session["freshness"] == "unknown"
    assert (
        agents["Alice"]
        .post(
            f"/api/agent/claims/{claimed['Alice']['id']}/reports",
            json={
                "report_key": "late-progress",
                "kind": "progress",
                "summary": "Continuing after reassignment.",
            },
        )
        .status_code
        == 404
    )

    engine.dispose()
    restarted = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert (
        restarted.post(
            "/api/login",
            json={
                "email": "drew@example.com",
                "password": "correct horse battery staple",
            },
        ).status_code
        == 200
    )
    pending = restarted.get(
        f"/api/tasks/{claimed['Alice']['task']['id']}"
    ).json()
    assert pending["reassignment"]["state"] == "uncertain"
    retried = restarted.post(f"/api/reassignments/{reassignment['id']}/retry")
    assert retried.status_code == 200
    assert retried.json()["state"] == "synced"
    assert retried.json()["attempts"] == 2
    assert assignments == 1
    transferred = next(
        lease
        for lease in restarted.get("/api/branch-leases").json()
        if lease["plan_item_id"] == claimed["Alice"]["task"]["id"]
    )
    assert transferred["status"] == "reassigned"
    assert transferred["owner"]["id"] == members["Charlie"]["id"]
    blocked_detail = restarted.get(
        f"/api/tasks/{claimed['Drew']['task']['id']}"
    ).json()
    assert blocked_detail["context"]["valid"] is False
    assert blocked_detail["decisions"][0]["id"] == decision_id
    repeated = restarted.post(
        f"/api/tasks/{claimed['Alice']['task']['id']}/reassign",
        json=payload,
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == reassignment["id"]
    assert (
        restarted.post(
            f"/api/tasks/{claimed['Alice']['task']['id']}/reassign",
            json={**payload, "unfinished_work": "Different handling."},
        ).status_code
        == 409
    )

    charlie_token = charlie.post("/api/agent-credentials").json()["token"]
    charlie_agent = TestClient(
        app,
        headers={
            "Authorization": f"Bearer {charlie_token}",
            "X-Requested-With": "workspace",
        },
    )
    charlie_session = str(uuid4())
    charlie_agent.post(
        "/api/agent/work-sessions",
        json={"id": charlie_session, "label": "Charlie Codex"},
    )
    monkeypatch.setattr(
        claim_routes,
        "issue_owner",
        lambda *args: {
            "team_id": "linear-team-1",
            "assignee_id": "linear-charlie",
        },
    )
    new_claim = charlie_agent.post(
        f"/api/agent/work-sessions/{charlie_session}/claims",
        json={"task_id": claimed["Alice"]["task"]["id"]},
    )
    assert new_claim.status_code == 201, new_claim.text
    assert new_claim.json()["context"]["revision"] == 2
    assert new_claim.json()["context"]["upstream_evidence"] == [
        "Unfinished work: Keep Alice's branch for reference; start clean."
    ]
