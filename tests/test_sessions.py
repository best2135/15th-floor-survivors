from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.main import app
from tests.scenarios import connect_test_github, setup_coordinator


def join_member(coordinator: TestClient, name: str) -> TestClient:
    email = f"{name.lower()}@example.com"
    token = coordinator.post("/api/invitations", json={"email": email}).json()[
        "token"
    ]
    client = TestClient(app, headers={"X-Requested-With": "workspace"})
    response = client.post(
        "/api/join",
        json={
            "token": token,
            "name": name,
            "password": f"secure password for {name.lower()}",
        },
    )
    assert response.status_code == 201
    return client


def activate_prompt_branch(
    client: TestClient,
    prompt_id: str,
    suffix: str,
) -> dict:
    reserved = client.post(
        f"/api/prompt-requests/{prompt_id}/branch-lease",
        json={
            "reservation_key": f"reserve-{suffix}",
            "branch": f"codex/{suffix}",
        },
    )
    assert reserved.status_code == 200, reserved.text
    lease = reserved.json()
    confirmed = client.post(
        f"/api/branch-leases/{lease['id']}/confirm",
        json={
            "confirmation_key": f"confirm-{suffix}",
            "environment_key": "t3-environment-alice",
            "base_commit": "a" * 40,
            "head_commit": "b" * 40,
            "ahead_count": 1,
            "behind_count": 0,
            "clean": True,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def test_shared_session_messages_prompts_and_internal_ideas():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    alice = join_member(coordinator, "Alice")
    bob = join_member(coordinator, "Bob")
    members = coordinator.get("/api/workspace").json()["members"]
    member_ids = {member["name"]: member["id"] for member in members}
    payload = {
        "session_key": "shared-room-v1",
        "title": "Improve onboarding",
        "workflow": "prompt",
        "permission_mode": "workspace_write",
        "participant_ids": [member_ids["Drew"], member_ids["Alice"]],
    }
    created = coordinator.post("/api/collaboration-sessions", json=payload)
    assert created.status_code == 201, created.text
    room = created.json()
    session_id = room["session"]["id"]
    assert room["session"]["workflow"] == "prompt"
    assert [event["sequence"] for event in room["events"]] == [1]
    assert (
        coordinator.post(
            "/api/collaboration-sessions", json=payload
        ).status_code
        == 200
    )
    assert (
        coordinator.post(
            "/api/collaboration-sessions",
            json={**payload, "title": "Another room"},
        ).status_code
        == 409
    )
    assert (
        bob.post(
            f"/api/collaboration-sessions/{session_id}/messages",
            json={"event_key": "bob-message", "body": "Can I join?"},
        ).status_code
        == 403
    )
    message = {
        "event_key": "message-one",
        "body": "Let us tighten the onboarding flow.",
    }
    assert (
        alice.post(
            f"/api/collaboration-sessions/{session_id}/messages",
            json=message,
        ).status_code
        == 201
    )
    assert (
        alice.post(
            f"/api/collaboration-sessions/{session_id}/messages",
            json=message,
        ).status_code
        == 200
    )
    assert (
        alice.post(
            f"/api/collaboration-sessions/{session_id}/messages",
            json={**message, "body": "Different content."},
        ).status_code
        == 409
    )
    prompt = coordinator.post(
        f"/api/collaboration-sessions/{session_id}/prompt-requests",
        json={
            "request_key": "review-onboarding",
            "target_member_id": member_ids["Alice"],
            "prompt": "Review the onboarding flow and propose a focused fix.",
            "permission_mode": "read_only",
        },
    )
    assert prompt.status_code == 201
    prompt_id = prompt.json()["id"]
    assert prompt.json()["status"] == "waiting_for_owner"
    assert (
        coordinator.post(
            f"/api/prompt-requests/{prompt_id}/approve"
        ).status_code
        == 404
    )
    approved = alice.post(f"/api/prompt-requests/{prompt_id}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert (
        alice.post(f"/api/prompt-requests/{prompt_id}/approve").status_code
        == 200
    )
    assert (
        alice.post(f"/api/prompt-requests/{prompt_id}/decline").status_code
        == 409
    )
    idea = alice.post(
        f"/api/collaboration-sessions/{session_id}/ideas",
        json={
            "idea_key": "guided-setup",
            "title": "Guided setup",
            "body": "Show project readiness before the first prompt.",
        },
    )
    assert idea.status_code == 201
    idea_id = idea.json()["id"]
    edited = alice.patch(
        f"/api/ideas/{idea_id}",
        json={
            "title": "Guided project setup",
            "body": "Show repository readiness before the first prompt.",
        },
    )
    assert edited.status_code == 200
    assert edited.json()["revision"] == 2
    sourced_session = {
        "session_key": "guided-setup-room",
        "title": "Guided project setup",
        "workflow": "prompt",
        "permission_mode": "workspace_write",
        "participant_ids": [member_ids["Drew"], member_ids["Alice"]],
        "source_idea_id": idea_id,
    }
    assert (
        coordinator.post(
            "/api/collaboration-sessions", json=sourced_session
        ).status_code
        == 422
    )
    assert (
        bob.patch(
            f"/api/ideas/{idea_id}",
            json={"title": "Taken over", "body": "Another member edit."},
        ).status_code
        == 404
    )
    assert (
        alice.post(
            f"/api/ideas/{idea_id}/status", json={"status": "accepted"}
        ).status_code
        == 403
    )
    accepted = coordinator.post(
        f"/api/ideas/{idea_id}/status", json={"status": "accepted"}
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["revision"] == 2
    assert (
        coordinator.post(
            f"/api/ideas/{idea_id}/status", json={"status": "rejected"}
        ).status_code
        == 409
    )
    converted = coordinator.post(
        "/api/collaboration-sessions", json=sourced_session
    )
    assert converted.status_code == 201, converted.text
    assert converted.json()["source_idea"]["id"] == idea_id
    assert converted.json()["session"]["source_idea_revision"] == 2
    assert converted.json()["events"][0]["data"]["source_idea_id"] == idea_id
    assert (
        coordinator.post(
            "/api/collaboration-sessions", json=sourced_session
        ).status_code
        == 200
    )
    assert (
        alice.patch(
            f"/api/ideas/{idea_id}",
            json={
                "title": "Late edit",
                "body": "Accepted ideas are immutable.",
            },
        ).status_code
        == 409
    )

    def post_message(client, key):
        return client.post(
            f"/api/collaboration-sessions/{session_id}/messages",
            json={"event_key": key, "body": f"Concurrent message {key}."},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda item: post_message(*item),
                (
                    (coordinator, f"parallel-{uuid4().hex[:8]}"),
                    (alice, f"parallel-{uuid4().hex[:8]}"),
                ),
            )
        )
    assert [response.status_code for response in responses] == [201, 201]
    detail = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()
    sequences = [event["sequence"] for event in detail["events"]]
    assert sequences == list(range(1, len(sequences) + 1))
    assert detail["ideas"][0]["status"] == "accepted"
    assert detail["prompt_requests"][0]["status"] == "approved"
    assert len(coordinator.get("/api/collaboration-sessions").json()) == 2


def test_structured_session_rejects_agent_prompts():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    member = coordinator.get("/api/workspace").json()["current_member"]
    created = coordinator.post(
        "/api/collaboration-sessions",
        json={
            "session_key": "structured-room-v1",
            "title": "Structured release",
            "workflow": "structured",
            "permission_mode": "workspace_write",
            "participant_ids": [member["id"]],
        },
    ).json()
    response = coordinator.post(
        f"/api/collaboration-sessions/{created['session']['id']}/prompt-requests",
        json={
            "request_key": "hidden-prompt",
            "target_member_id": member["id"],
            "prompt": "Skip structured delivery.",
            "permission_mode": "workspace_write",
        },
    )
    assert response.status_code == 409


def test_owner_dispatches_an_approved_prompt_to_t3_once():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    connect_test_github(workspace.member["id"])
    alice = join_member(coordinator, "Alice")
    members = coordinator.get("/api/workspace").json()["members"]
    member_ids = {member["name"]: member["id"] for member in members}
    room = coordinator.post(
        "/api/collaboration-sessions",
        json={
            "session_key": "t3-dispatch-room",
            "title": "T3 dispatch",
            "workflow": "prompt",
            "permission_mode": "workspace_write",
            "participant_ids": [member_ids["Drew"], member_ids["Alice"]],
        },
    ).json()
    prompt = coordinator.post(
        f"/api/collaboration-sessions/{room['session']['id']}/prompt-requests",
        json={
            "request_key": "t3-dispatch-prompt",
            "target_member_id": member_ids["Alice"],
            "prompt": "Implement the approved focused change.",
            "permission_mode": "workspace_write",
        },
    ).json()
    start_url = f"/api/prompt-requests/{prompt['id']}/t3-start"
    start_payload = {"start_key": "t3-dispatch-attempt"}
    assert alice.post(start_url, json=start_payload).status_code == 409
    assert coordinator.post(start_url, json=start_payload).status_code == 404
    assert (
        alice.post(f"/api/prompt-requests/{prompt['id']}/approve").status_code
        == 200
    )
    missing_branch = alice.post(start_url, json=start_payload)
    assert missing_branch.status_code == 409
    assert "branch" in missing_branch.json()["detail"].lower()
    activate_prompt_branch(alice, prompt["id"], "t3-dispatch")
    started = alice.post(start_url, json=start_payload)
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "starting"
    assert started.json()["prompt"] == prompt["prompt"]
    assert alice.post(start_url, json=start_payload).json() == started.json()
    assert (
        alice.post(
            start_url,
            json={"start_key": "another-t3-attempt"},
        ).status_code
        == 409
    )

    event_url = f"/api/prompt-requests/{prompt['id']}/t3-events"
    event = {
        "event_key": "t3-dispatch-running",
        "prompt_request_id": prompt["id"],
        "attempt_id": started.json()["attempt_id"],
        "status": "running",
        "body": "T3 accepted the approved prompt.",
        "external_turn_id": "t3-turn-1",
    }
    assert alice.post(event_url, json=event).status_code == 200
    assert alice.post(event_url, json=event).status_code == 200
    assert (
        alice.post(
            event_url,
            json={
                **event,
                "event_key": "unsafe-t3-evidence",
                "status": "completed",
                "changed_files": [
                    {
                        "path": "C:\\Users\\Alice\\secret.txt",
                        "kind": "modified",
                        "additions": 1,
                        "deletions": 0,
                    }
                ],
            },
        ).status_code
        == 422
    )
    completed = alice.post(
        event_url,
        json={
            **event,
            "event_key": "t3-dispatch-completed",
            "status": "completed",
            "body": "T3 completed the linked prompt.",
            "checkpoint_ref": "refs/t3/checkpoints/thread-1/turn/1",
            "changed_files": [
                {
                    "path": "frontend/src/App.tsx",
                    "kind": "modified",
                    "additions": 8,
                    "deletions": 3,
                }
            ],
        },
    )
    assert completed.status_code == 200
    attempt = completed.json()["attempts"][0]
    assert attempt["backend"] == "t3"
    assert attempt["environment_id"] is None
    assert attempt["status"] == "completed"
    assert attempt["external_turn_id"] == "t3-turn-1"
    assert attempt["checkpoint_ref"] == ("refs/t3/checkpoints/thread-1/turn/1")
    assert attempt["changed_files"] == [
        {
            "path": "frontend/src/App.tsx",
            "kind": "modified",
            "additions": 8,
            "deletions": 3,
        }
    ]
    detail = coordinator.get(
        f"/api/collaboration-sessions/{room['session']['id']}"
    ).json()
    assert (
        len(
            [
                item
                for item in detail["events"]
                if item["body"] == "T3 accepted the approved prompt."
            ]
        )
        == 1
    )
    parallel_prompts = []
    for suffix in ("one", "two"):
        created = coordinator.post(
            f"/api/collaboration-sessions/{room['session']['id']}"
            "/prompt-requests",
            json={
                "request_key": f"parallel-t3-{suffix}",
                "target_member_id": member_ids["Alice"],
                "prompt": f"Run parallel candidate {suffix}.",
                "permission_mode": "workspace_write",
            },
        ).json()
        assert (
            alice.post(
                f"/api/prompt-requests/{created['id']}/approve"
            ).status_code
            == 200
        )
        parallel_prompts.append(created)

    def signed_in_alice():
        client = TestClient(
            app,
            headers={"X-Requested-With": "workspace"},
        )
        assert (
            client.post(
                "/api/login",
                json={
                    "email": "alice@example.com",
                    "password": "secure password for alice",
                },
            ).status_code
            == 200
        )
        return client

    alice_clients = [signed_in_alice(), signed_in_alice()]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda item: item[0].post(
                    f"/api/prompt-requests/{item[1]['id']}/t3-start",
                    json={"start_key": f"start-{item[1]['request_key']}"},
                ),
                zip(alice_clients, parallel_prompts, strict=True),
            )
        )
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(
        response for response in responses if response.status_code == 200
    )
    winner_data = winner.json()
    winner_prompt_id = winner_data["prompt_request_id"]
    assert (
        alice.post(
            f"/api/prompt-requests/{winner_prompt_id}/t3-events",
            json={
                "event_key": "parallel-t3-running",
                "prompt_request_id": winner_prompt_id,
                "attempt_id": winner_data["attempt_id"],
                "status": "running",
                "body": "The winning T3 prompt is running.",
                "external_turn_id": "parallel-t3-turn",
            },
        ).status_code
        == 200
    )
    cancelled = alice.post(f"/api/prompt-requests/{winner_prompt_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancellation_requested"
    interrupted = alice.post(
        f"/api/prompt-requests/{winner_prompt_id}/t3-events",
        json={
            "event_key": "parallel-t3-interrupted",
            "prompt_request_id": winner_prompt_id,
            "attempt_id": winner_data["attempt_id"],
            "status": "interrupted",
            "body": "The linked T3 prompt was interrupted.",
            "external_turn_id": "parallel-t3-turn",
        },
    )
    assert interrupted.status_code == 200
    assert interrupted.json()["status"] == "interrupted"


def test_prompt_session_promotes_only_after_requests_settle():
    workspace = setup_coordinator()
    coordinator = workspace.coordinator
    member = coordinator.get("/api/workspace").json()["current_member"]
    room = coordinator.post(
        "/api/collaboration-sessions",
        json={
            "session_key": "promotion-room-v1",
            "title": "Promote this work",
            "workflow": "prompt",
            "permission_mode": "workspace_write",
            "participant_ids": [member["id"]],
        },
    ).json()
    session_id = room["session"]["id"]
    prompt = coordinator.post(
        f"/api/collaboration-sessions/{session_id}/prompt-requests",
        json={
            "request_key": "promotion-prompt-v1",
            "target_member_id": member["id"],
            "prompt": "Plan an API contract change that spans several owners.",
            "permission_mode": "workspace_write",
        },
    ).json()
    coordinator.post(f"/api/prompt-requests/{prompt['id']}/approve")
    warning = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()["warnings"]
    assert warning == [
        "The discussion may change a shared contract or dependency."
    ]
    context = coordinator.get(
        f"/api/collaboration-sessions/{session_id}"
    ).json()
    selected_event = next(
        event["id"]
        for event in context["events"]
        if event["kind"] == "prompt_request"
    )
    selection = {"event_ids": [selected_event], "idea_ids": []}
    assert (
        coordinator.post(
            f"/api/collaboration-sessions/{session_id}/promote",
            json=selection,
        ).status_code
        == 409
    )
    cancelled = coordinator.post(f"/api/prompt-requests/{prompt['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    promoted = coordinator.post(
        f"/api/collaboration-sessions/{session_id}/promote",
        json=selection,
    )
    assert promoted.status_code == 200
    assert promoted.json()["session"]["workflow"] == "structured"
    assert promoted.json()["promotion"]["event_ids"] == [selected_event]
    assert (
        promoted.json()["promotion"]["context"]["messages"][0]["body"]
        == "Plan an API contract change that spans several owners."
    )
    assert (
        coordinator.post(
            f"/api/collaboration-sessions/{session_id}/promote",
            json=selection,
        ).status_code
        == 200
    )
    assert (
        coordinator.post(
            f"/api/collaboration-sessions/{session_id}/prompt-requests",
            json={
                "request_key": "post-promotion-prompt",
                "target_member_id": member["id"],
                "prompt": "Bypass structured delivery.",
                "permission_mode": "workspace_write",
            },
        ).status_code
        == 409
    )
    token = coordinator.post("/api/agent-credentials").json()["token"]
    agent = TestClient(
        app,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Requested-With": "workspace",
        },
    )
    plan = agent.post(
        "/api/agent/plans",
        json={
            "submission_key": "promoted-plan-v1",
            "collaboration_session_id": session_id,
            "title": "Promoted plan",
            "tasks": [
                {
                    "key": "promoted-task",
                    "title": "Deliver promoted work",
                    "description": "Implement the curated session outcome.",
                    "acceptance_criteria": ["The selected context is used."],
                    "suggested_owner_member_id": member["id"],
                    "owner_rationale": "Owns the promoted session.",
                    "context": "Use the curated promotion context.",
                    "contracts": [],
                    "dependencies": [],
                }
            ],
        },
    )
    assert plan.status_code == 201, plan.text
    assert plan.json()["collaboration_session_id"] == session_id
