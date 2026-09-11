from fastapi.testclient import TestClient

from backend.app.main import app


def test_coordinator_creates_private_workspace():
    with TestClient(app, headers={"X-Requested-With": "workspace"}) as client:
        assert client.get("/api/workspace").status_code == 401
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
        assert response.status_code == 201, response.text
        overview = client.get("/api/workspace").json()
        assert overview["name"] == "15th Floor"
        assert overview["members"][0]["name"] == "Drew"
        assert overview["members"][0]["role"] == "coordinator"
        assert "password_hash" not in str(overview)


def test_invited_members_join_once_without_coordinator_privileges():
    coordinator = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert (
        coordinator.post(
            "/api/setup",
            json={
                "setup_key": "test-setup-key-with-at-least-32-characters",
                "workspace_name": "15th Floor",
                "name": "Drew",
                "email": "drew@example.com",
                "password": "correct horse battery staple",
            },
        ).status_code
        == 201
    )
    invite = coordinator.post(
        "/api/invitations", json={"email": "alice@example.com"}
    )
    assert invite.status_code == 201, invite.text
    alice = TestClient(app, headers={"X-Requested-With": "workspace"})
    join = {
        "token": invite.json()["token"],
        "name": "Alice",
        "password": "a secure member password",
    }
    assert (
        alice.post(
            "/api/join", json={**join, "role": "coordinator"}
        ).status_code
        == 422
    )
    assert alice.post("/api/join", json=join).status_code == 201
    assert (
        alice.get("/api/workspace").json()["current_member"]["role"]
        == "member"
    )
    assert (
        alice.post(
            "/api/invitations", json={"email": "intruder@example.com"}
        ).status_code
        == 403
    )
    assert alice.post("/api/join", json=join).status_code == 400
    members = coordinator.get("/api/workspace").json()["members"]
    assert [m["name"] for m in members] == ["Drew", "Alice"]
    outsider = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert outsider.get("/api/workspace").status_code == 401
    assert (
        outsider.post(
            "/api/join", json={**join, "token": "x" * 43}
        ).status_code
        == 400
    )


def test_sign_in_survives_new_app_client_and_logout_revokes_session():
    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    data = {
        "setup_key": "test-setup-key-with-at-least-32-characters",
        "workspace_name": "15th Floor",
        "name": "Drew",
        "email": "drew@example.com",
        "password": "correct horse battery staple",
    }
    assert client.post("/api/setup", json=data).status_code == 201
    assert client.post("/api/setup", json=data).status_code == 409
    assert client.post("/api/logout").status_code == 204
    assert client.get("/api/workspace").status_code == 401
    fresh = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert (
        fresh.post(
            "/api/login",
            json={"email": data["email"], "password": "wrong password here"},
        ).status_code
        == 401
    )
    assert (
        fresh.post(
            "/api/login",
            json={"email": data["email"], "password": data["password"]},
        ).status_code
        == 200
    )
    cookie = fresh.cookies.get("workspace_session")
    assert fresh.get("/api/workspace").json()["name"] == "15th Floor"
    assert fresh.post("/api/logout").status_code == 204
    fresh.cookies.set("workspace_session", cookie)
    assert fresh.get("/api/workspace").status_code == 401


def test_invitation_capacity_revocation_and_csrf():
    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    data = {
        "setup_key": "test-setup-key-with-at-least-32-characters",
        "workspace_name": "15th Floor",
        "name": "Drew",
        "email": "drew@example.com",
        "password": "correct horse battery staple",
    }
    assert client.post("/api/setup", json=data).status_code == 201
    first = client.post(
        "/api/invitations", json={"email": "alice@example.com"}
    ).json()
    assert (
        client.post(
            "/api/invitations", json={"email": "bob@example.com"}
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/invitations", json={"email": "eve@example.com"}
        ).status_code
        == 409
    )
    assert client.delete("/api/invitations/" + first["id"]).status_code == 204
    assert (
        client.post(
            "/api/join",
            json={
                "token": first["token"],
                "name": "Alice",
                "password": "a secure member password",
            },
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/invitations", json={"email": "eve@example.com"}
        ).status_code
        == 201
    )
    assert client.get("/api/invitations").status_code == 200
    assert (
        client.post(
            "/api/logout", headers={"Origin": "https://evil.example"}
        ).status_code
        == 403
    )
    client.headers.pop("X-Requested-With")
    assert client.post("/api/logout").status_code == 403


def test_repeated_failed_sign_in_is_throttled():
    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    for _ in range(10):
        assert (
            client.post(
                "/api/login",
                json={
                    "email": "nobody@example.com",
                    "password": "not a real password",
                },
            ).status_code
            == 401
        )
    assert (
        client.post(
            "/api/login",
            json={
                "email": "nobody@example.com",
                "password": "not a real password",
            },
        ).status_code
        == 429
    )


def test_invitation_expiry_has_an_explicit_timezone():
    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    client.post(
        "/api/setup",
        json={
            "setup_key": "test-setup-key-with-at-least-32-characters",
            "workspace_name": "15th Floor",
            "name": "Drew",
            "email": "drew@example.com",
            "password": "correct horse battery staple",
        },
    )
    invitation = client.post(
        "/api/invitations", json={"email": "alice@example.com"}
    ).json()
    assert invitation["expires_at"].endswith(("Z", "+00:00"))


def test_concurrent_invitation_acceptance_is_single_use():
    from concurrent.futures import ThreadPoolExecutor

    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    client.post(
        "/api/setup",
        json={
            "setup_key": "test-setup-key-with-at-least-32-characters",
            "workspace_name": "15th Floor",
            "name": "Drew",
            "email": "drew@example.com",
            "password": "correct horse battery staple",
        },
    )
    token = client.post(
        "/api/invitations", json={"email": "alice@example.com"}
    ).json()["token"]

    def accept(_):
        with TestClient(
            app, headers={"X-Requested-With": "workspace"}
        ) as person:
            return person.post(
                "/api/join",
                json={
                    "token": token,
                    "name": "Alice",
                    "password": "secure member passphrase",
                },
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(accept, range(2))) == [201, 400]
    assert len(client.get("/api/workspace").json()["members"]) == 2


def test_membership_and_session_survive_a_separate_server_process():
    import json
    import os
    import subprocess
    import sys

    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    client.post(
        "/api/setup",
        json={
            "setup_key": "test-setup-key-with-at-least-32-characters",
            "workspace_name": "15th Floor",
            "name": "Drew",
            "email": "drew@example.com",
            "password": "correct horse battery staple",
        },
    )
    code = """import json, os
from fastapi.testclient import TestClient
from backend.app.main import app
with TestClient(app) as client:
    client.cookies.set('workspace_session', os.environ['TEST_SESSION'])
    response = client.get('/api/workspace')
    assert response.status_code == 200
    print(json.dumps(response.json()))
"""
    result = subprocess.check_output(
        [sys.executable, "-c", code],
        text=True,
        env={
            **os.environ,
            "TEST_SESSION": client.cookies.get("workspace_session"),
        },
    )
    assert json.loads(result)["members"][0]["email"] == "drew@example.com"


def test_setup_and_expiry_boundaries(monkeypatch):
    from datetime import timedelta

    from backend.app.api import deps as api_module

    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    setup = {
        "setup_key": "☃" * 32,
        "workspace_name": "15th Floor",
        "name": "Drew",
        "email": "drew@example.com",
        "password": "correct horse battery staple",
    }
    assert client.post("/api/setup", json=setup).status_code == 403
    setup["setup_key"] = "test-setup-key-with-at-least-32-characters"
    assert client.post("/api/setup", json=setup).status_code == 201
    token = client.post(
        "/api/invitations", json={"email": "alice@example.com"}
    ).json()["token"]
    current = api_module.now()
    monkeypatch.setattr(
        "backend.app.api.routes.invitations.now",
        lambda: current + timedelta(days=3),
    )
    assert (
        client.post(
            "/api/join",
            json={
                "token": token,
                "name": "Alice",
                "password": "secure member password",
            },
        ).status_code
        == 400
    )
    monkeypatch.setattr(api_module, "now", lambda: current + timedelta(days=8))
    assert client.get("/api/workspace").status_code == 401
