from datetime import timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from backend.app.core.db import engine
from backend.app.main import app
from backend.app.models import EnvironmentPairing, LocalEnvironment, now
from backend.environment import normalize_usage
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
