import asyncio
import json
import os
import socket
import subprocess
import sys
import time

import httpx
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from backend.app.main import app


def test_mcp_initialize_tools_and_activity_round_trip():
    human = TestClient(app, headers={"X-Requested-With": "workspace"})
    assert (
        human.post(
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
    token = human.post("/api/agent-credentials").json()["token"]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    server = f"http://127.0.0.1:{port}"
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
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
                        "report_activity",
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
                    human.delete("/api/agent-credentials")
                    denied = await client.call_tool(
                        "report_activity", {"summary": "Old connection"}
                    )
                    assert denied.isError
                    assert token not in denied.model_dump_json()

        asyncio.run(protocol())
        sessions = human.get("/api/work-sessions").json()
        assert len(sessions) == 1
        assert sessions[0]["summary"] == "Reading the approved task."
        assert sessions[0]["freshness"] == "unknown"
        assert human.get("/api/plans").json()[0]["title"] == "MCP plan"
        json.dumps(sessions)
    finally:
        process.terminate()
        process.wait(timeout=10)
        assert process.stderr is not None
        assert token.encode() not in process.stderr.read()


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
