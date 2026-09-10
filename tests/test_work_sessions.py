from fastapi.testclient import TestClient

from backend.app.main import app


def human_client():
    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    response = client.post(
        "/api/setup",
        json={
            "setup_key": "test-setup-key-with-at-least-32-characters",
            "workspace_name": "15th Floor",
            "name": "Drew",
            "email": "drew@example.com",
            "password": "correct horse battery staple",
        },
    )
    assert response.status_code == 201
    return client


def test_agent_credential_reports_only_its_own_session():
    human = human_client()
    issued = human.post("/api/agent-credentials")
    assert issued.status_code == 201, issued.text
    token = issued.json()["token"]
    agent = TestClient(
        app,
        headers={
            "X-Requested-With": "workspace",
            "Authorization": f"Bearer {token}",
        },
    )
    identity = agent.get("/api/agent/identity")
    assert identity.status_code == 200
    assert identity.json()["member"]["name"] == "Drew"
    assert (
        agent.post(
            "/api/invitations", json={"email": "eve@example.com"}
        ).status_code
        == 401
    )
    assert agent.post("/api/agent-credentials").status_code == 401
    session_id = "ab027261-401a-482b-98cf-37666589da64"
    created = agent.post(
        "/api/agent/work-sessions",
        json={"id": session_id, "label": "Codex CLI"},
    )
    assert created.status_code == 200, created.text
    assert (
        agent.post(
            "/api/agent/work-sessions",
            json={"id": session_id, "label": "Codex CLI"},
        ).status_code
        == 200
    )
    updated = agent.post(
        f"/api/agent/work-sessions/{session_id}/activity",
        json={"summary": "Inspecting the assigned work."},
    )
    assert updated.status_code == 200
    assert (
        agent.post(
            f"/api/agent/work-sessions/{session_id}/activity",
            json={"summary": "spoof", "member_id": "someone-else"},
        ).status_code
        == 422
    )
    sessions = human.get("/api/work-sessions").json()
    assert len(sessions) == 1
    assert sessions[0]["summary"] == "Inspecting the assigned work."
    assert sessions[0]["freshness"] == "recent"
    assert sessions[0]["last_reported_at"]
    assert token not in str(sessions)
    assert human.delete("/api/agent-credentials").status_code == 204
    assert agent.get("/api/agent/identity").status_code == 401
    assert human.get("/api/work-sessions").json()[0]["freshness"] == "unknown"


def test_member_isolation_revocation_and_stale_activity(
    monkeypatch,
):
    from datetime import timedelta

    from backend.app.api.routes import agents as api_module

    human = human_client()
    invite = human.post(
        "/api/invitations", json={"email": "alice@example.com"}
    ).json()["token"]
    alice = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert (
        alice.post(
            "/api/join",
            json={
                "token": invite,
                "name": "Alice",
                "password": "secure member password",
            },
        ).status_code
        == 201
    )
    token = human.post("/api/agent-credentials").json()["token"]
    agent = TestClient(
        app,
        headers={
            "X-Requested-With": "workspace",
            "Authorization": f"Bearer {token}",
        },
    )
    session_id = "a8549929-24b0-4a28-b9fa-7123e039df21"
    assert (
        agent.post(
            "/api/agent/work-sessions",
            json={"id": session_id, "label": "Codex"},
        ).status_code
        == 200
    )
    alice_token = alice.post("/api/agent-credentials").json()["token"]
    other = TestClient(
        app,
        headers={
            "X-Requested-With": "workspace",
            "Authorization": f"Bearer {alice_token}",
        },
    )
    assert (
        other.post(
            "/api/agent/work-sessions",
            json={"id": session_id, "label": "Other"},
        ).status_code
        == 403
    )
    assert (
        other.post(
            f"/api/agent/work-sessions/{session_id}/activity",
            json={"summary": "spoof"},
        ).status_code
        == 404
    )
    assert len(alice.get("/api/work-sessions").json()) == 1
    assert TestClient(app).get("/api/work-sessions").status_code == 401
    time = api_module.now()
    monkeypatch.setattr(api_module, "now", lambda: time + timedelta(minutes=6))
    assert alice.get("/api/work-sessions").json()[0]["freshness"] == "unknown"
    assert len(human.get("/api/workspace").json()["members"]) == 2
    replacement = human.post("/api/agent-credentials").json()["token"]
    assert replacement != token
    assert agent.get("/api/agent/identity").status_code == 401


def test_overview_returns_the_latest_session_for_each_member():
    from uuid import uuid4

    human = human_client()
    token = human.post("/api/agent-credentials").json()["token"]
    agent = TestClient(
        app,
        headers={
            "X-Requested-With": "workspace",
            "Authorization": f"Bearer {token}",
        },
    )
    for label in ("Earlier session", "Latest session"):
        response = agent.post(
            "/api/agent/work-sessions",
            json={
                "id": str(uuid4()),
                "label": label,
            },
        )
        assert response.status_code == 200
    sessions = human.get("/api/work-sessions").json()
    assert len(sessions) == 1
    assert sessions[0]["label"] == "Latest session"
