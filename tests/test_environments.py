from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from starlette.websockets import WebSocketDisconnect

from backend.app.api.routes.environments import claim_next_prompt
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


def test_fresh_exhausted_usage_blocks_new_prompt_work():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    member = coordinator.get("/api/workspace").json()["current_member"]
    pairing = coordinator.post("/api/environments/pairing-codes").json()
    environment_id = str(uuid4())
    paired = TestClient(app, headers={"X-Requested-With": "workspace"}).post(
        "/api/agent-environments/pair",
        json={
            "code": pairing["code"],
            "environment_id": environment_id,
            "label": "Drew Windows",
            "platform": "windows",
        },
    )
    agent = TestClient(
        app,
        headers={
            "Authorization": f"Bearer {paired.json()['token']}",
            "X-Requested-With": "workspace",
        },
    )

    def report_usage(remaining: int):
        return agent.post(
            "/api/agent-environments/heartbeat",
            json={
                "usage_sharing": True,
                "session_remaining": remaining,
                "session_resets_at": (now() + timedelta(hours=1)).isoformat(),
                "usage_checked_at": now().isoformat(),
            },
        )

    session = coordinator.post(
        "/api/collaboration-sessions",
        json={
            "session_key": "usage-room-v1",
            "title": "Usage limits",
            "workflow": "prompt",
            "permission_mode": "workspace_write",
            "participant_ids": [member["id"]],
        },
    ).json()
    prompt_payload = {
        "request_key": "usage-prompt-v1",
        "target_member_id": member["id"],
        "prompt": "Run the next focused change.",
        "permission_mode": "workspace_write",
    }
    assert report_usage(0).json()["usage_state"] == "exhausted"
    blocked = coordinator.post(
        f"/api/collaboration-sessions/{session['session']['id']}"
        "/prompt-requests",
        json=prompt_payload,
    )
    assert blocked.status_code == 409
    assert "exhausted" in blocked.json()["detail"]

    assert report_usage(50).status_code == 200
    prompt = coordinator.post(
        f"/api/collaboration-sessions/{session['session']['id']}"
        "/prompt-requests",
        json=prompt_payload,
    ).json()
    assert report_usage(0).status_code == 200
    assert (
        coordinator.post(
            f"/api/prompt-requests/{prompt['id']}/approve"
        ).status_code
        == 409
    )
    assert report_usage(50).status_code == 200
    assert (
        coordinator.post(
            f"/api/prompt-requests/{prompt['id']}/approve"
        ).status_code
        == 200
    )
    assert report_usage(0).status_code == 200
    assert claim_next_prompt(UUID(environment_id)) is None
    assert report_usage(50).status_code == 200
    claimed = claim_next_prompt(UUID(environment_id))
    assert claimed is not None
    assert claimed["prompt_request_id"] == prompt["id"]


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
        attempt_id = command.pop("attempt_id")
        UUID(attempt_id)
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
                    "attempt_id": attempt_id,
                    "status": "running",
                    "body": "Codex started the approved prompt.",
                },
            }
        )
        assert socket.receive_json() == {"type": "ack"}
        socket.send_json(
            {
                "type": "permission_request",
                "data": {
                    "event_key": "permission-one",
                    "prompt_request_id": prompt["id"],
                    "attempt_id": attempt_id,
                    "request_key": "42",
                    "kind": "command",
                    "summary": "Run the repository checks.",
                },
            }
        )
        assert socket.receive_json() == {"type": "ack"}
        waiting = coordinator.get(
            f"/api/collaboration-sessions/{session_id}"
        ).json()["permission_requests"][0]
        assert waiting["status"] == "waiting"
        decided = coordinator.post(
            f"/api/permission-requests/{waiting['id']}/decision",
            json={"decision": "approved"},
        )
        assert decided.status_code == 200
        socket.send_json(
            {"type": "heartbeat", "data": {"usage_sharing": False}}
        )
        assert socket.receive_json() == {"type": "ack"}
        assert socket.receive_json() == {
            "type": "permission_decision",
            "request_key": "42",
            "decision": "accept",
        }
        socket.send_json(
            {
                "type": "prompt_event",
                "data": {
                    "event_key": "socket-run-resumed",
                    "prompt_request_id": prompt["id"],
                    "attempt_id": attempt_id,
                    "status": "running",
                    "body": "Codex resumed after owner approval.",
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
                    "attempt_id": attempt_id,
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
    assert detail["prompt_requests"][0]["attempts"][0]["status"] == "completed"
    assert detail["permission_requests"][0]["status"] == "approved"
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
    sent = []

    class FakeAppServer:
        def __init__(self, timeout):
            assert timeout == 60
            self.messages = [
                {
                    "id": 91,
                    "method": "item/commandExecution/requestApproval",
                    "params": {"command": "pytest"},
                },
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

        def poll_message(self, _timeout):
            return self.messages.pop(0)

        def send(self, payload):
            sent.append(payload)

    monkeypatch.setattr(environment_client, "CodexAppServer", FakeAppServer)
    events = []
    permissions = []
    codex_prompt(
        "Review the repository.",
        "/project",
        "read_only",
        lambda status, body: events.append((status, body)),
        lambda request_id, kind, summary: (
            permissions.append((request_id, kind, summary)) or "accept"
        ),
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
    assert permissions == [("91", "command", "pytest")]
    assert sent == [{"id": 91, "result": {"decision": "accept"}}]
    assert safe_shared_text("api_key=very-secret-value") == (
        "Output withheld because it may contain a credential."
    )


def test_interrupted_prompt_retries_as_a_new_attempt():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    member = coordinator.get("/api/workspace").json()["current_member"]
    pairing = coordinator.post("/api/environments/pairing-codes").json()
    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    token = client.post(
        "/api/agent-environments/pair",
        json={
            "code": pairing["code"],
            "environment_id": str(uuid4()),
            "label": "Drew Windows",
            "platform": "windows",
        },
    ).json()["token"]
    room = coordinator.post(
        "/api/collaboration-sessions",
        json={
            "session_key": "retry-room-v1",
            "title": "Retry execution",
            "workflow": "prompt",
            "permission_mode": "read_only",
            "participant_ids": [member["id"]],
        },
    ).json()
    session_id = room["session"]["id"]
    prompt = coordinator.post(
        f"/api/collaboration-sessions/{session_id}/prompt-requests",
        json={
            "request_key": "retry-prompt-v1",
            "target_member_id": member["id"],
            "prompt": "Inspect the project.",
            "permission_mode": "read_only",
        },
    ).json()
    coordinator.post(f"/api/prompt-requests/{prompt['id']}/approve")
    headers = {"Authorization": f"Bearer {token}"}
    with client.websocket_connect(
        "/api/agent-environments/connect", headers=headers
    ) as socket:
        first = socket.receive_json()
        assert first["prompt_request_id"] == prompt["id"]
        socket.send_json(
            {
                "type": "permission_request",
                "data": {
                    "event_key": "retry-permission",
                    "prompt_request_id": prompt["id"],
                    "attempt_id": first["attempt_id"],
                    "request_key": "retry-request-1",
                    "kind": "file_change",
                    "summary": "Apply the proposed file changes.",
                },
            }
        )
        assert socket.receive_json() == {"type": "ack"}
    interrupted = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()["prompt_requests"][0]
    assert interrupted["status"] == "interrupted"
    assert interrupted["attempts"][0]["status"] == "interrupted"
    permission = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()["permission_requests"][0]
    assert permission["status"] == "declined"
    retried = coordinator.post(f"/api/prompt-requests/{prompt['id']}/retry")
    assert retried.status_code == 200
    assert retried.json()["status"] == "approved"
    with client.websocket_connect(
        "/api/agent-environments/connect", headers=headers
    ) as socket:
        second = socket.receive_json()
        assert second["attempt_id"] != first["attempt_id"]
        socket.send_json(
            {
                "type": "prompt_event",
                "data": {
                    "event_key": "retry-running",
                    "prompt_request_id": prompt["id"],
                    "attempt_id": second["attempt_id"],
                    "status": "running",
                    "body": "Retry running.",
                },
            }
        )
        assert socket.receive_json() == {"type": "ack"}
        cancelled = coordinator.post(
            f"/api/prompt-requests/{prompt['id']}/cancel"
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancellation_requested"
        socket.send_json(
            {"type": "heartbeat", "data": {"usage_sharing": False}}
        )
        assert socket.receive_json() == {"type": "ack"}
        assert socket.receive_json() == {
            "type": "cancel_prompt",
            "prompt_request_id": prompt["id"],
            "attempt_id": second["attempt_id"],
        }
        socket.send_json(
            {
                "type": "prompt_event",
                "data": {
                    "event_key": "retry-cancelled",
                    "prompt_request_id": prompt["id"],
                    "attempt_id": second["attempt_id"],
                    "status": "cancelled",
                    "body": "The owner cancelled the retry.",
                },
            }
        )
        assert socket.receive_json() == {"type": "ack"}
    completed = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()["prompt_requests"][0]
    assert [attempt["status"] for attempt in completed["attempts"]] == [
        "interrupted",
        "cancelled",
    ]


def test_codex_prompt_interrupts_the_active_turn(monkeypatch):
    from backend import environment as environment_client

    calls = []

    class FakeAppServer:
        def __init__(self, timeout):
            assert timeout == 60

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def response(self, request_id, method, params=None):
            calls.append((request_id, method, params))
            if method == "thread/start":
                return {"thread": {"id": "thread-1"}}
            if method == "turn/start":
                return {"turn": {"id": "turn-1"}}
            return {}

        def poll_message(self, _timeout):
            return None

    monkeypatch.setattr(environment_client, "CodexAppServer", FakeAppServer)
    events = []
    codex_prompt(
        "Inspect the repository.",
        "/project",
        "read_only",
        lambda status, body: events.append((status, body)),
        control=lambda: "cancel",
    )
    assert calls[-1] == (
        4,
        "turn/interrupt",
        {"threadId": "thread-1", "turnId": "turn-1"},
    )
    assert events == [
        ("cancelled", "The environment owner cancelled this run.")
    ]
