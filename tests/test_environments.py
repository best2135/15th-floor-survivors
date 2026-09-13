from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from starlette.websockets import WebSocketDisconnect

from backend.app.core.db import engine
from backend.app.main import app
from backend.app.models import EnvironmentPairing, LocalEnvironment, now
from backend.environment import codex_prompt, normalize_usage, safe_shared_text
from tests.scenarios import setup_coordinator
from tests.test_sessions import join_member


def test_environment_pairing_usage_privacy_and_revocation():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    alice = join_member(coordinator, "Alice")
    pairing = coordinator.post("/api/environments/pairing-codes")
    assert pairing.status_code == 201
    code = pairing.json()["code"]
    environment_id = str(uuid4())
    pair_payload = {
        "code": code,
        "environment_id": environment_id,
        "label": "Drew Windows",
        "platform": "windows",
    }
    unauthenticated = TestClient(
        app, headers={"X-Requested-With": "workspace"}
    )
    paired = unauthenticated.post(
        "/api/agent-environments/pair", json=pair_payload
    )
    assert paired.status_code == 201, paired.text
    token = paired.json()["token"]
    assert paired.json()["member"]["name"] == "Drew"
    repeated = unauthenticated.post(
        "/api/agent-environments/pair", json=pair_payload
    )
    assert repeated.status_code == 200
    assert repeated.json()["token"] == token
    assert (
        unauthenticated.post(
            "/api/agent-environments/pair",
            json={**pair_payload, "environment_id": str(uuid4())},
        ).status_code
        == 409
    )
    with Session(engine) as db:
        environment = db.get(LocalEnvironment, UUID(environment_id))
        assert environment is not None
        assert environment.token_hash != token
        assert environment.token_ciphertext != token

    agent = TestClient(
        app,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Requested-With": "workspace",
        },
    )
    checked_at = now()
    heartbeat = agent.post(
        "/api/agent-environments/heartbeat",
        json={
            "capabilities": ["codex_app_server", "usage_limits"],
            "usage_sharing": True,
            "session_remaining": 74,
            "session_resets_at": (checked_at + timedelta(hours=3)).isoformat(),
            "weekly_remaining": 46,
            "weekly_resets_at": (checked_at + timedelta(days=4)).isoformat(),
            "usage_checked_at": checked_at.isoformat(),
        },
    )
    assert heartbeat.status_code == 200, heartbeat.text
    assert heartbeat.json()["usage_state"] == "available"
    visible = coordinator.get("/api/environments").json()[0]
    assert visible["connection"] == "connected"
    assert visible["session_remaining"] == 74
    assert "token" not in str(visible).lower()
    assert (
        agent.post(
            "/api/agent-environments/heartbeat",
            json={
                "usage_sharing": True,
                "session_remaining": 101,
            },
        ).status_code
        == 422
    )
    assert (
        agent.post(
            "/api/agent-environments/heartbeat",
            json={
                "usage_sharing": False,
                "session_remaining": 50,
            },
        ).status_code
        == 422
    )
    private = agent.post(
        "/api/agent-environments/heartbeat",
        json={"usage_sharing": False},
    )
    assert private.status_code == 200
    assert private.json()["usage_state"] == "private"
    assert private.json()["session_remaining"] is None
    assert (
        alice.delete(f"/api/environments/{environment_id}").status_code == 404
    )
    assert (
        coordinator.delete(f"/api/environments/{environment_id}").status_code
        == 204
    )
    assert (
        agent.post(
            "/api/agent-environments/heartbeat",
            json={"usage_sharing": False},
        ).status_code
        == 401
    )


def test_expired_environment_pairing_is_rejected():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    pairing = coordinator.post("/api/environments/pairing-codes").json()
    with Session(engine) as db:
        record = db.exec(select(EnvironmentPairing)).one()
        record.expires_at = now() - timedelta(seconds=1)
        db.add(record)
        db.commit()
    response = TestClient(app, headers={"X-Requested-With": "workspace"}).post(
        "/api/agent-environments/pair",
        json={
            "code": pairing["code"],
            "environment_id": str(uuid4()),
            "label": "Expired environment",
            "platform": "windows",
        },
    )
    assert response.status_code == 401


def test_codex_usage_is_normalized_without_account_metadata():
    normalized = normalize_usage(
        {
            "accountId": "private-account",
            "rateLimitsByLimitId": {
                "codex": {
                    "planType": "private-plan",
                    "primary": {
                        "usedPercent": 28,
                        "windowDurationMins": 300,
                        "resetsAt": 1_800_000_000,
                    },
                    "secondary": {
                        "usedPercent": 61,
                        "windowDurationMins": 10_080,
                        "resetsAt": 1_800_086_400,
                    },
                }
            },
        }
    )
    assert normalized["session_remaining"] == 72
    assert normalized["weekly_remaining"] == 39
    assert "accountId" not in normalized
    assert "planType" not in normalized


def test_environment_socket_claims_and_reports_an_approved_prompt():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    member = coordinator.get("/api/workspace").json()["current_member"]
    pairing = coordinator.post("/api/environments/pairing-codes").json()
    environment_id = str(uuid4())
    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    token = client.post(
        "/api/agent-environments/pair",
        json={
            "code": pairing["code"],
            "environment_id": environment_id,
            "label": "Drew Windows",
            "platform": "windows",
        },
    ).json()["token"]
    room = coordinator.post(
        "/api/collaboration-sessions",
        json={
            "session_key": "socket-room-v1",
            "title": "Socket execution",
            "workflow": "prompt",
            "permission_mode": "read_only",
            "participant_ids": [member["id"]],
        },
    ).json()
    session_id = room["session"]["id"]
    prompt = coordinator.post(
        f"/api/collaboration-sessions/{session_id}/prompt-requests",
        json={
            "request_key": "socket-prompt-v1",
            "target_member_id": member["id"],
            "prompt": "Review the repository without changing files.",
            "permission_mode": "read_only",
        },
    ).json()
    coordinator.post(f"/api/prompt-requests/{prompt['id']}/approve")

    with client.websocket_connect(
        "/api/agent-environments/connect",
        headers={"Authorization": f"Bearer {token}"},
    ) as socket:
        command = socket.receive_json()
        assert command == {
            "type": "prompt",
            "prompt_request_id": prompt["id"],
            "prompt": "Review the repository without changing files.",
            "permission_mode": "read_only",
        }
        socket.send_json(
            {
                "type": "prompt_event",
                "data": {
                    "event_key": "socket-run-started",
                    "prompt_request_id": prompt["id"],
                    "status": "running",
                    "body": "Codex started the approved prompt.",
                },
            }
        )
        assert socket.receive_json() == {"type": "ack"}
        socket.send_json(
            {
                "type": "prompt_event",
                "data": {
                    "event_key": "socket-run-completed",
                    "prompt_request_id": prompt["id"],
                    "status": "completed",
                    "body": "The repository review completed successfully.",
                },
            }
        )
        assert socket.receive_json() == {"type": "ack"}
    detail = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()
    assert detail["prompt_requests"][0]["status"] == "completed"
    assert any(
        event["kind"] == "agent_message"
        and event["body"] == "The repository review completed successfully."
        for event in detail["events"]
    )

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/agent-environments/connect"):
            pass


def test_codex_prompt_uses_the_requested_sandbox_and_streams_safe_output(
    monkeypatch,
):
    from backend import environment as environment_client

    calls = []

    class FakeAppServer:
        def __init__(self, timeout):
            assert timeout == 60
            self.messages = [
                {
                    "method": "item/agentMessage/delta",
                    "params": {"delta": "Review complete.\n"},
                },
                {
                    "method": "turn/completed",
                    "params": {"turn": {"status": "completed"}},
                },
            ]

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def response(self, request_id, method, params=None):
            calls.append((request_id, method, params))
            if method == "thread/start":
                return {"thread": {"id": "thread-1"}}
            return {"turn": {"id": "turn-1"}}

        def next_message(self):
            return self.messages.pop(0)

    monkeypatch.setattr(environment_client, "CodexAppServer", FakeAppServer)
    events = []
    codex_prompt(
        "Review the repository.",
        "/project",
        "read_only",
        lambda status, body: events.append((status, body)),
    )
    assert calls[0][2]["sandbox"] == "read-only"
    assert calls[0][2]["cwd"] == "/project"
    assert calls[1][2]["input"] == [
        {"type": "text", "text": "Review the repository."}
    ]
    assert events == [
        ("running", "Review complete."),
        ("completed", "Codex completed the approved prompt."),
    ]
    assert safe_shared_text("api_key=very-secret-value") == (
        "Output withheld because it may contain a credential."
    )
