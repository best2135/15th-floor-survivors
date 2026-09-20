from datetime import timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend import usage_reporter
from backend.app.core.db import engine
from backend.app.main import app
from backend.app.models import EnvironmentPairing, LocalEnvironment, now
from backend.usage_reporter import normalize_usage
from tests.scenarios import connect_test_github, setup_coordinator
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


def test_usage_reporter_has_no_execution_capability(monkeypatch):
    monkeypatch.setattr(
        usage_reporter,
        "codex_usage",
        lambda: {"session_remaining": 50},
    )
    payload = usage_reporter.heartbeat_payload(True)
    assert payload["capabilities"] == ["usage_limits"]
    assert payload["session_remaining"] == 50


def test_fresh_exhausted_usage_blocks_new_prompt_work():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    member = coordinator.get("/api/workspace").json()["current_member"]
    connect_test_github(member["id"])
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
    lease = coordinator.post(
        f"/api/prompt-requests/{prompt['id']}/branch-lease",
        json={
            "reservation_key": "usage-branch-reservation",
            "branch": "codex/usage-branch",
        },
    ).json()
    assert (
        coordinator.post(
            f"/api/branch-leases/{lease['id']}/confirm",
            json={
                "confirmation_key": "usage-branch-confirmation",
                "environment_key": environment_id,
                "base_commit": "a" * 40,
                "head_commit": "b" * 40,
                "ahead_count": 1,
                "behind_count": 0,
                "clean": True,
            },
        ).status_code
        == 200
    )
    assert report_usage(0).status_code == 200
    start_url = f"/api/prompt-requests/{prompt['id']}/t3-start"
    assert (
        coordinator.post(
            start_url,
            json={"start_key": "usage-t3-attempt"},
        ).status_code
        == 409
    )
    assert report_usage(50).status_code == 200
    assert (
        coordinator.post(
            start_url,
            json={"start_key": "usage-t3-attempt"},
        ).status_code
        == 200
    )
