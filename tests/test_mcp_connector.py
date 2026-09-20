import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
from uuid import uuid4

import httpx
import pytest
import uvicorn
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from backend import connector
from backend.app.main import app
from tests.scenarios import setup_coordinator


def test_mcp_initialize_tools_and_activity_round_trip(monkeypatch, capfd):
    from backend.app import plan_sync
    from backend.app import review_handoffs as reviews
    from backend.app.api.routes import claims, github, plans

    workspace = setup_coordinator()
    human = workspace.coordinator
    member = workspace.member
    monkeypatch.setattr(
        plans,
        "inspect_workspace",
        lambda api_key: {
            "teams": [
                {
                    "id": "linear-team-1",
                    "name": "Product",
                    "members": [
                        {
                            "id": "linear-drew",
                            "name": "Drew",
                            "email": "drew@example.com",
                        }
                    ],
                }
            ]
        },
    )
    assert (
        human.post(
            "/api/linear/connection",
            json={
                "api_key": "lin_api_test_key_with_enough_characters",
                "team_id": "linear-team-1",
                "mappings": [
                    {
                        "member_id": member["id"],
                        "linear_user_id": "linear-drew",
                    }
                ],
            },
        ).status_code
        == 200
    )
    monkeypatch.setattr(
        plan_sync,
        "create_issue",
        lambda *args: {
            "id": "linear-issue-1",
            "identifier": "PRO-1",
            "url": "https://linear.app/product/issue/PRO-1",
        },
    )
    monkeypatch.setattr(
        claims,
        "issue_owner",
        lambda *args: {
            "team_id": "linear-team-1",
            "assignee_id": "linear-drew",
        },
    )
    monkeypatch.setattr(
        github,
        "inspect_repository",
        lambda *args: {
            "repository": {
                "id": "101",
                "name": "example/project",
                "url": "https://github.com/example/project",
                "default_branch": "main",
                "required_checks": [],
                "required_checks_known": True,
            },
            "collaborators": [{"id": "1", "login": "drew"}],
        },
    )
    assert (
        human.post(
            "/api/github/connection",
            json={
                "token": "github_pat_test_token_with_enough_characters",
                "repository": "example/project",
                "mappings": [
                    {"member_id": member["id"], "github_user_id": "1"}
                ],
            },
        ).status_code
        == 200
    )
    monkeypatch.setattr(
        reviews,
        "pull_request",
        lambda *args: {
            "id": "700",
            "number": 7,
            "url": "https://github.com/example/project/pull/7",
            "title": "PRO-1: Test MCP proposal",
            "body": "Implements PRO-1.",
            "state": "open",
            "draft": False,
            "merged": False,
            "merged_at": None,
            "merge_commit_sha": None,
            "author_id": "1",
            "author_login": "drew",
            "head_branch": "codex/mcp-task",
            "head_sha": "a" * 40,
            "head_repository_id": "101",
            "base_branch": "main",
            "base_repository_id": "101",
        },
    )
    token = human.post("/api/agent-credentials").json()["token"]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    server = f"http://127.0.0.1:{port}"
    service = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )
    service.install_signal_handlers = lambda: None
    thread = threading.Thread(target=service.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            try:
                if (
                    httpx.get(f"{server}/api/setup", timeout=1).status_code
                    == 200
                ):
                    break
            except httpx.HTTPError:
                time.sleep(0.05)
        else:
            raise AssertionError("Test service did not start")

        async def protocol():
            params = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-c",
                    "import os; from backend.connector import build_mcp; "
                    "build_mcp(os.environ['MCP_TEST_SERVER'], "
                    "os.environ['MCP_TEST_TOKEN']).run()",
                ],
                env={
                    **os.environ,
                    "MCP_TEST_SERVER": server,
                    "MCP_TEST_TOKEN": token,
                },
            )
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as client:
                    await client.initialize()
                    tools = await client.list_tools()
                    assert {tool.name for tool in tools.tools} == {
                        "check_connection",
                        "claim_next_task",
                        "claim_task",
                        "confirm_branch_checkout",
                        "acknowledge_context",
                        "report_task_progress",
                        "report_task_blocker",
                        "get_claim_decisions",
                        "handoff_pull_request",
                        "report_activity",
                        "report_branch_evidence",
                        "submit_plan",
                    }
                    session_tools = [
                        tool
                        for tool in tools.tools
                        if tool.name != "submit_plan"
                    ]
                    assert all(
                        "member_id" not in str(tool.inputSchema)
                        for tool in session_tools
                    )
                    checked = await client.call_tool("check_connection", {})
                    assert not checked.isError
                    assert token not in checked.model_dump_json()
                    checked_data = checked.structuredContent
                    assert (
                        checked_data
                        and checked_data["member"]["name"] == "Drew"
                    )
                    assert checked_data["claim"] is None
                    assert checked_data["decisions"] == []
                    result = await client.call_tool(
                        "report_activity",
                        {"summary": "Reading the approved task."},
                    )
                    assert not result.isError
                    assert (
                        result.structuredContent
                        and result.structuredContent["summary"]
                        == "Reading the approved task."
                    )
                    again = await client.call_tool("check_connection", {})
                    assert (
                        again.structuredContent["session"]["id"]
                        == checked_data["session"]["id"]
                    )
                    draft = await client.call_tool(
                        "submit_plan",
                        {
                            "submission_key": "mcp-plan-v1",
                            "title": "MCP plan",
                            "tasks": [
                                {
                                    "key": "mcp-task",
                                    "title": "Test MCP proposal",
                                    "description": "Verify draft submission.",
                                    "acceptance_criteria": [
                                        "The proposal remains a draft."
                                    ],
                                    "suggested_owner_member_id": checked_data[
                                        "member"
                                    ]["id"],
                                    "owner_rationale": "Owns this test.",
                                    "context": "Protocol boundary test.",
                                    "contracts": [],
                                    "dependencies": [],
                                }
                            ],
                        },
                    )
                    assert not draft.isError
                    assert draft.structuredContent
                    assert draft.structuredContent["status"] == "draft"
                    approved = human.post(
                        f"/api/plans/{draft.structuredContent['id']}/approve"
                    )
                    assert approved.status_code == 200, approved.text
                    task = approved.json()["tasks"][0]
                    claimed = await client.call_tool(
                        "claim_task",
                        {"task_id": task["id"]},
                    )
                    assert not claimed.isError
                    assert claimed.structuredContent
                    assert (
                        claimed.structuredContent["context"]["revision"] == 1
                    )
                    repeated = await client.call_tool(
                        "claim_task",
                        {"task_id": task["id"]},
                    )
                    assert (
                        repeated.structuredContent["id"]
                        == (claimed.structuredContent["id"])
                    )
                    confirmed = await client.call_tool(
                        "confirm_branch_checkout",
                        {
                            "lease_id": claimed.structuredContent[
                                "branch_lease"
                            ]["id"],
                            "confirmation_key": "mcp-confirm-1",
                            "environment_key": "mcp-codex",
                            "base_commit": "0" * 40,
                            "head_commit": "a" * 40,
                            "ahead_count": 1,
                            "behind_count": 0,
                            "clean": True,
                        },
                    )
                    assert not confirmed.isError
                    assert confirmed.structuredContent["status"] == "active"
                    branch_evidence = await client.call_tool(
                        "report_branch_evidence",
                        {
                            "lease_id": claimed.structuredContent[
                                "branch_lease"
                            ]["id"],
                            "event_key": "mcp-branch-evidence",
                            "environment_key": "mcp-codex",
                            "base_commit": "0" * 40,
                            "head_commit": "a" * 40,
                            "ahead_count": 1,
                            "behind_count": 0,
                            "clean": True,
                            "run_active": False,
                            "remote_exists": True,
                        },
                    )
                    assert not branch_evidence.isError
                    stale = await client.call_tool(
                        "acknowledge_context",
                        {
                            "claim_id": claimed.structuredContent["id"],
                            "context_revision_id": str(uuid4()),
                        },
                    )
                    assert stale.isError
                    acknowledged = await client.call_tool(
                        "acknowledge_context",
                        {
                            "claim_id": claimed.structuredContent["id"],
                            "context_revision_id": claimed.structuredContent[
                                "context"
                            ]["id"],
                        },
                    )
                    assert not acknowledged.isError
                    assert (
                        acknowledged.structuredContent[
                            "acknowledged_context_revision"
                        ]
                        == 1
                    )
                    progress = await client.call_tool(
                        "report_task_progress",
                        {
                            "claim_id": claimed.structuredContent["id"],
                            "report_key": "mcp-progress-1",
                            "summary": "Implementing the approved task.",
                            "changed_files": ["backend/app/models.py"],
                        },
                    )
                    assert not progress.isError
                    repeated_progress = await client.call_tool(
                        "report_task_progress",
                        {
                            "claim_id": claimed.structuredContent["id"],
                            "report_key": "mcp-progress-1",
                            "summary": "Implementing the approved task.",
                            "changed_files": ["backend/app/models.py"],
                        },
                    )
                    assert (
                        repeated_progress.structuredContent["id"]
                        == (progress.structuredContent["id"])
                    )
                    blocker = await client.call_tool(
                        "report_task_blocker",
                        {
                            "claim_id": claimed.structuredContent["id"],
                            "report_key": "mcp-implementation-blocker",
                            "blocker_kind": "implementation",
                            "summary": (
                                "The implementation choice needs review."
                            ),
                        },
                    )
                    assert not blocker.isError
                    decisions = await client.call_tool(
                        "get_claim_decisions",
                        {"claim_id": claimed.structuredContent["id"]},
                    )
                    assert decisions.structuredContent["decisions"] == []
                    handed_off = await client.call_tool(
                        "handoff_pull_request",
                        {
                            "claim_id": claimed.structuredContent["id"],
                            "pull_number": 7,
                            "verification_evidence": ["pytest: passed"],
                        },
                    )
                    assert (
                        handed_off.structuredContent["status"]
                        == "awaiting_review"
                    )
                    resumed = await client.call_tool("check_connection", {})
                    assert resumed.structuredContent["claim"] is None
                    assert resumed.structuredContent["decisions"] == []
                    next_task = await client.call_tool("claim_next_task", {})
                    assert next_task.structuredContent == {
                        "claim": None,
                        "reason": (
                            "No eligible assigned work remains. "
                            "Stop this session."
                        ),
                    }
                    denied_report = await client.call_tool(
                        "report_task_progress",
                        {
                            "claim_id": str(uuid4()),
                            "report_key": "wrong-claim",
                            "summary": "Writing another claim.",
                        },
                    )
                    assert denied_report.isError
                    human.delete("/api/agent-credentials")
                    denied = await client.call_tool(
                        "report_activity", {"summary": "Old connection"}
                    )
                    assert denied.isError
                    assert token not in denied.model_dump_json()

        asyncio.run(protocol())
        sessions = human.get("/api/work-sessions").json()
        assert len(sessions) == 1
        assert sessions[0]["summary"] == "Awaiting review: PR #7."
        assert sessions[0]["freshness"] == "unknown"
        assert human.get("/api/plans").json()[0]["title"] == "MCP plan"
        json.dumps(sessions)
    finally:
        service.should_exit = True
        thread.join(timeout=10)
        captured = capfd.readouterr()
        assert token not in captured.out
        assert token not in captured.err


def test_connector_cli_requires_secure_server_and_interactive_login():
    for server in ("http://remote.example", "https://example.com:bad"):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "backend.connector",
                "serve",
                "--server",
                server,
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0
        assert not result.stdout
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "backend.connector",
            "login",
            "--server",
            "http://localhost:5173",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert not result.stdout


def test_connector_cli_distinguishes_auth_and_network_failures(
    monkeypatch, capsys
):
    monkeypatch.setattr(
        sys,
        "argv",
        ["connector", "login", "--server", "http://localhost:5173"],
    )
    monkeypatch.setattr(
        connector,
        "login",
        lambda server: (_ for _ in ()).throw(ValueError("Sign-in failed.")),
    )
    with pytest.raises(SystemExit):
        connector.main()
    assert "Sign-in failed." in capsys.readouterr().err

    monkeypatch.setattr(
        connector,
        "login",
        lambda server: (_ for _ in ()).throw(
            httpx.ConnectError("network unavailable")
        ),
    )
    with pytest.raises(SystemExit):
        connector.main()
    assert "workspace is unavailable" in capsys.readouterr().err
