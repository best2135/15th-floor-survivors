"""Local MCP connector with credentials kept out of tool inputs and output."""

import argparse
import getpass
import sys
from typing import Any, cast
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import keyring
from fastmcp import FastMCP
from keyring.errors import KeyringError

SERVICE = "team-workspace-agent"


def server_url(value: str) -> str:
    url = urlsplit(value.strip())
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
        or url.path not in {"", "/"}
    ):
        raise ValueError(
            "Use the workspace origin, "
            "for example https://workspace.example.com."
        )
    _ = url.port
    if url.scheme == "http" and url.hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise ValueError("Use HTTPS; HTTP is allowed only on loopback.")
    return value.strip().rstrip("/")


def build_mcp(server: str, token: str) -> FastMCP:
    server = server_url(server)
    session_id = str(uuid4())
    mcp = FastMCP(
        "Team workspace",
        instructions=(
            "Use check_connection when the user starts a work session. "
            "Use report_activity for meaningful, concise status updates. "
            "The coordinator's agent may use submit_plan to create a draft. "
            "Use claim_task only for approved work. Read its context, "
            "AGENTS.md, and relevant local code before acknowledge_context. "
            "Confirm the reserved branch checkout before writing and report "
            "normalized branch evidence after Git state changes. "
            "Use report_task_progress and report_task_blocker for claimed "
            "work. Retrieve coordinator resolutions with get_claim_decisions. "
            "Use handoff_pull_request only after refreshing from main and "
            "running the task's verification checks. "
            "After a review handoff, use claim_next_task once. If no eligible "
            "work remains, report that result and stop without polling. "
            "Exclude credentials, source code and full conversations. "
            "Reports do not prove ongoing execution. No background loop."
        ),
    )

    async def request(path: str, body: dict | None = None) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(
                base_url=server,
                timeout=15,
                follow_redirects=False,
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Requested-With": "workspace",
                },
            ) as client:
                response = await client.request(
                    "POST" if body is not None else "GET", path, json=body
                )
        except httpx.HTTPError:
            raise ValueError(
                "Workspace unavailable. Retry after reconnecting."
            ) from None
        if response.status_code == 401:
            raise ValueError(
                "Agent access expired or revoked. Run connector login again."
            )
        if not response.is_success:
            raise ValueError(
                "Workspace rejected this request. Check ownership and input."
            )
        return response.json()

    @mcp.tool()
    async def check_connection() -> dict[str, Any]:
        """Identify the member and record this user-started work session."""
        identity = await request("/api/agent/identity")
        session = await request(
            "/api/agent/work-sessions", {"id": session_id, "label": "Codex"}
        )
        resumed = await request(
            f"/api/agent/work-sessions/{session_id}/resume", {}
        )
        return {
            "member": identity["member"],
            "workspace": identity["workspace"],
            "session": session,
            "claim": resumed["claim"],
            "decisions": resumed["decisions"],
        }

    @mcp.tool()
    async def report_activity(summary: str) -> dict[str, Any]:
        """Report session activity, without implying ongoing execution."""
        summary = summary.strip()
        if not 1 <= len(summary) <= 280:
            raise ValueError(
                "Use a status summary between 1 and 280 characters."
            )
        await request(
            "/api/agent/work-sessions", {"id": session_id, "label": "Codex"}
        )
        return await request(
            f"/api/agent/work-sessions/{session_id}/activity",
            {"summary": summary},
        )

    @mcp.tool()
    async def submit_plan(
        submission_key: str,
        title: str,
        tasks: list[dict[str, Any]],
        collaboration_session_id: str | None = None,
    ) -> dict[str, Any]:
        """Submit a draft for coordinator review without approving it."""
        return await request(
            "/api/agent/plans",
            {
                "submission_key": submission_key,
                "title": title,
                "tasks": tasks,
                "collaboration_session_id": collaboration_session_id,
            },
        )

    @mcp.tool()
    async def claim_task(task_id: str) -> dict[str, Any]:
        """Claim approved assigned work and receive its context package."""
        await request(
            "/api/agent/work-sessions", {"id": session_id, "label": "Codex"}
        )
        return await request(
            f"/api/agent/work-sessions/{session_id}/claims",
            {"task_id": task_id},
        )

    @mcp.tool()
    async def confirm_branch_checkout(
        lease_id: str,
        confirmation_key: str,
        environment_key: str,
        base_commit: str,
        head_commit: str,
        ahead_count: int,
        behind_count: int,
        clean: bool,
    ) -> dict[str, Any]:
        """Confirm the clean local checkout reserved by a claimed task."""
        return await request(
            f"/api/agent/branch-leases/{lease_id}/confirm",
            {
                "confirmation_key": confirmation_key,
                "environment_key": environment_key,
                "base_commit": base_commit,
                "head_commit": head_commit,
                "ahead_count": ahead_count,
                "behind_count": behind_count,
                "clean": clean,
            },
        )

    @mcp.tool()
    async def report_branch_evidence(
        lease_id: str,
        event_key: str,
        environment_key: str,
        base_commit: str,
        head_commit: str,
        ahead_count: int,
        behind_count: int,
        clean: bool,
        run_active: bool,
        remote_exists: bool,
        error: str | None = None,
    ) -> dict[str, Any]:
        """Report normalized branch state without private local data."""
        return await request(
            f"/api/agent/branch-leases/{lease_id}/evidence",
            {
                "event_key": event_key,
                "environment_key": environment_key,
                "base_commit": base_commit,
                "head_commit": head_commit,
                "ahead_count": ahead_count,
                "behind_count": behind_count,
                "clean": clean,
                "run_active": run_active,
                "remote_exists": remote_exists,
                "error": error,
            },
        )

    @mcp.tool()
    async def claim_next_task() -> dict[str, Any]:
        """Claim this owner's next eligible task after a review handoff."""
        await request(
            "/api/agent/work-sessions", {"id": session_id, "label": "Codex"}
        )
        return await request(
            f"/api/agent/work-sessions/{session_id}/claims/next",
            {},
        )

    @mcp.tool()
    async def acknowledge_context(
        claim_id: str,
        context_revision_id: str,
    ) -> dict[str, Any]:
        """Acknowledge context after inspecting the local repository."""
        return await request(
            f"/api/agent/claims/{claim_id}/acknowledgments",
            {"context_revision_id": context_revision_id},
        )

    @mcp.tool()
    async def report_task_progress(
        claim_id: str,
        report_key: str,
        summary: str,
        changed_files: list[str] | None = None,
        contracts: list[str] | None = None,
        evidence: list[str] | None = None,
    ) -> dict[str, Any]:
        """Persist concise progress for the active claimed task."""
        return await request(
            f"/api/agent/claims/{claim_id}/reports",
            {
                "report_key": report_key,
                "kind": "progress",
                "summary": summary,
                "changed_files": changed_files or [],
                "contracts": contracts or [],
                "evidence": evidence or [],
            },
        )

    @mcp.tool()
    async def report_task_blocker(
        claim_id: str,
        report_key: str,
        blocker_kind: str,
        summary: str,
        changed_files: list[str] | None = None,
        contracts: list[str] | None = None,
        evidence: list[str] | None = None,
    ) -> dict[str, Any]:
        """Report an implementation, scope, or contract blocker."""
        return await request(
            f"/api/agent/claims/{claim_id}/reports",
            {
                "report_key": report_key,
                "kind": "blocker",
                "blocker_kind": blocker_kind,
                "summary": summary,
                "changed_files": changed_files or [],
                "contracts": contracts or [],
                "evidence": evidence or [],
            },
        )

    @mcp.tool()
    async def get_claim_decisions(claim_id: str) -> dict[str, Any]:
        """Retrieve open and resolved coordinator decisions for a claim."""
        decisions = cast(
            list[dict[str, Any]],
            await request(f"/api/agent/claims/{claim_id}/decisions"),
        )
        return {"decisions": decisions}

    @mcp.tool()
    async def handoff_pull_request(
        claim_id: str,
        pull_number: int,
        verification_evidence: list[str],
    ) -> dict[str, Any]:
        """Submit a pull request and verification evidence for human review."""
        return await request(
            f"/api/agent/claims/{claim_id}/review-handoff",
            {
                "pull_number": pull_number,
                "verification_evidence": verification_evidence,
            },
        )

    return mcp


def login(server: str) -> None:
    if not sys.stdin.isatty():
        raise ValueError("Run login in an interactive terminal.")
    email = input("Workspace email: ").strip()
    password = getpass.getpass("Workspace password: ")
    with httpx.Client(
        base_url=server,
        timeout=15,
        follow_redirects=False,
        headers={"X-Requested-With": "workspace"},
    ) as client:
        response = client.post(
            "/api/login", json={"email": email, "password": password}
        )
        if response.status_code == 429:
            raise ValueError(
                "Too many sign-in attempts. Wait before retrying."
            )
        if response.status_code == 401:
            raise ValueError(
                "Sign-in failed. Check your workspace email and password."
            )
        if not response.is_success:
            raise ValueError("Workspace rejected the sign-in request.")
        try:
            issued = client.post("/api/agent-credentials")
            if issued.status_code == 401:
                raise ValueError("Sign-in expired before agent authorization.")
            if not issued.is_success:
                raise ValueError("Could not authorize this agent connection.")
            try:
                keyring.set_password(SERVICE, server, issued.json()["token"])
            except KeyringError:
                try:
                    client.delete("/api/agent-credentials").raise_for_status()
                except httpx.HTTPError:
                    print(
                        "Revocation was not confirmed. Sign in to the web "
                        "workspace and choose Revoke my agent access.",
                        file=sys.stderr,
                    )
                raise
        finally:
            client.post("/api/logout")
    print("Agent access saved in the OS credential store. Expires in 30 days.")
    print("Follow the setup guide to add this connector and restart Codex.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Connect an existing Codex client to your workspace."
    )
    parser.add_argument("action", choices=["login", "serve"])
    parser.add_argument("--server", required=True, type=server_url)
    args = parser.parse_args()
    try:
        if args.action == "login":
            login(args.server)
        else:
            token = keyring.get_password(SERVICE, args.server)
            if not token:
                raise ValueError(
                    "No agent credential found. Run connector login first."
                )
            build_mcp(args.server, token).run(
                transport="stdio", show_banner=False, log_level="WARNING"
            )
    except ValueError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from None
    except KeyringError:
        print("The OS credential store is unavailable.", file=sys.stderr)
        raise SystemExit(1) from None
    except httpx.HTTPError:
        print(
            "The workspace is unavailable. Check the server address "
            "and network.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
