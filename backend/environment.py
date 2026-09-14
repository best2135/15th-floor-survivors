"""Pair a local Codex environment and report normalized usage."""

import argparse
import json
import platform
import queue
import subprocess
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import httpx
import keyring
from keyring.errors import KeyringError
from websockets.sync.client import connect

from backend.app.models import CREDENTIAL_PATTERN
from backend.connector import server_url

SERVICE = "team-workspace-environment"


class CodexAppServer:
    def __init__(self, timeout: float = 15):
        self.timeout = timeout
        self.process = subprocess.Popen(
            ["codex", "app-server", "--stdio"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )
        self.stdin = self.process.stdin
        stdout = self.process.stdout
        if self.stdin is None or stdout is None:
            self.process.kill()
            raise RuntimeError("Codex App Server did not open stdio.")
        self.messages: queue.Queue[dict[str, Any]] = queue.Queue()

        def read_stdout() -> None:
            for line in stdout:
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(message, dict):
                    self.messages.put(message)

        threading.Thread(target=read_stdout, daemon=True).start()
        self.send(
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "clientInfo": {
                        "name": "team-workspace",
                        "title": "Team workspace",
                        "version": "0.1.0",
                    },
                    "capabilities": {"experimentalApi": True},
                },
            }
        )
        self.response(1)
        self.send({"method": "initialized"})

    def send(self, payload: dict[str, Any]) -> None:
        if self.stdin is None:
            raise RuntimeError("Codex App Server is closed.")
        self.stdin.write(json.dumps(payload, separators=(",", ":")) + "\n")
        self.stdin.flush()

    def next_message(self) -> dict[str, Any]:
        message = self.poll_message(self.timeout)
        if message is None:
            raise RuntimeError("Codex App Server did not answer.")
        return message

    def poll_message(self, timeout: float) -> dict[str, Any] | None:
        try:
            return self.messages.get(timeout=timeout)
        except queue.Empty:
            return None

    def response(
        self,
        request_id: int,
        method: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if method:
            self.send(
                {
                    "id": request_id,
                    "method": method,
                    "params": params or {},
                }
            )
        while True:
            message = self.next_message()
            if message.get("id") != request_id:
                continue
            if message.get("error"):
                raise RuntimeError(
                    f"Codex App Server rejected {method or 'request'}."
                )
            result = message.get("result")
            if not isinstance(result, dict):
                raise RuntimeError("Codex App Server returned invalid data.")
            return result

    def close(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.kill()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


def normalize_usage(result: dict[str, Any]) -> dict[str, Any]:
    buckets = result.get("rateLimitsByLimitId")
    snapshot = buckets.get("codex") if isinstance(buckets, dict) else None
    if not isinstance(snapshot, dict):
        snapshot = result.get("rateLimits")
    if not isinstance(snapshot, dict):
        return {}
    windows = [snapshot.get("primary"), snapshot.get("secondary")]
    normalized: dict[str, Any] = {
        "usage_checked_at": datetime.now(UTC).isoformat()
    }
    for position, window in enumerate(windows):
        if not isinstance(window, dict):
            continue
        used = window.get("usedPercent")
        if not isinstance(used, (int, float)):
            continue
        duration = window.get("windowDurationMins")
        kind = (
            "weekly"
            if isinstance(duration, (int, float)) and duration >= 7 * 24 * 60
            else "session"
            if position == 0
            else "weekly"
        )
        normalized[f"{kind}_remaining"] = max(0, min(100, 100 - used))
        resets_at = window.get("resetsAt")
        if isinstance(resets_at, (int, float)) and resets_at > 0:
            normalized[f"{kind}_resets_at"] = datetime.fromtimestamp(
                resets_at, UTC
            ).isoformat()
    return normalized


def codex_usage(timeout: float = 10) -> dict[str, Any]:
    with CodexAppServer(timeout) as app_server:
        return normalize_usage(
            app_server.response(2, "account/rateLimits/read")
        )


def safe_shared_text(value: str) -> str:
    value = value.strip()
    if CREDENTIAL_PATTERN.search(value):
        return "Output withheld because it may contain a credential."
    return value[:1000] or "Codex completed without a text response."


def codex_prompt(
    prompt: str,
    project: str,
    permission_mode: str,
    publish,
    request_permission=None,
    control=None,
) -> None:
    sandbox = (
        "read-only" if permission_mode == "read_only" else "workspace-write"
    )
    with CodexAppServer(timeout=60) as app_server:
        started = app_server.response(
            2,
            "thread/start",
            {
                "cwd": project,
                "runtimeWorkspaceRoots": [project],
                "sandbox": sandbox,
                "approvalPolicy": "on-request",
                "ephemeral": False,
                "threadSource": "team-workspace",
            },
        )
        thread = started.get("thread")
        thread_id = thread.get("id") if isinstance(thread, dict) else None
        if not isinstance(thread_id, str):
            raise RuntimeError("Codex did not create a provider thread.")
        turn_started = app_server.response(
            3,
            "turn/start",
            {
                "threadId": thread_id,
                "input": [{"type": "text", "text": prompt}],
            },
        )
        turn = turn_started.get("turn")
        turn_id = turn.get("id") if isinstance(turn, dict) else None
        if not isinstance(turn_id, str):
            raise RuntimeError("Codex did not start a turn.")
        pending = ""
        while True:
            if control is not None and control() == "cancel":
                app_server.response(
                    4,
                    "turn/interrupt",
                    {"threadId": thread_id, "turnId": turn_id},
                )
                publish(
                    "cancelled", "The environment owner cancelled this run."
                )
                return
            message = app_server.poll_message(1)
            if message is None:
                continue
            method = message.get("method")
            params = message.get("params")
            request_id = message.get("id")
            permission_kinds = {
                "item/commandExecution/requestApproval": "command",
                "item/fileChange/requestApproval": "file_change",
            }
            if request_id is not None and method in permission_kinds:
                if not isinstance(params, dict) or request_permission is None:
                    app_server.send(
                        {
                            "id": request_id,
                            "result": {"decision": "decline"},
                        }
                    )
                    continue
                summary = safe_shared_text(
                    str(
                        params.get("command")
                        or params.get("reason")
                        or "Codex requested permission."
                    )
                )
                decision = request_permission(
                    str(request_id),
                    permission_kinds[method],
                    summary,
                )
                app_server.send(
                    {"id": request_id, "result": {"decision": decision}}
                )
                continue
            if method == "item/agentMessage/delta" and isinstance(
                params, dict
            ):
                delta = params.get("delta")
                if isinstance(delta, str):
                    pending += delta
                if "\n" in pending:
                    publish("running", safe_shared_text(pending))
                    pending = ""
            if method != "turn/completed" or not isinstance(params, dict):
                continue
            turn = params.get("turn")
            status = turn.get("status") if isinstance(turn, dict) else None
            if pending:
                publish("running", safe_shared_text(pending))
            if status == "completed":
                publish("completed", "Codex completed the approved prompt.")
                return
            if status in {"cancelled", "interrupted"}:
                publish(
                    "cancelled", "The environment owner cancelled this run."
                )
                return
            error = turn.get("error") if isinstance(turn, dict) else None
            detail = error.get("message") if isinstance(error, dict) else None
            publish("failed", safe_shared_text(str(detail or "Codex failed.")))
            return


def system_platform() -> str:
    name = platform.system().lower()
    if name == "windows":
        return "windows"
    if name == "linux":
        return "linux"
    raise ValueError("The local environment currently supports Windows only.")


def pair(server: str, label: str, project: str) -> None:
    code = input("Pairing code: ").strip()
    environment_id = str(uuid4())
    with httpx.Client(
        base_url=server,
        timeout=15,
        headers={"X-Requested-With": "workspace"},
    ) as client:
        response = client.post(
            "/api/agent-environments/pair",
            json={
                "code": code,
                "environment_id": environment_id,
                "label": label,
                "platform": system_platform(),
            },
        )
        if not response.is_success:
            raise ValueError("The workspace rejected this pairing code.")
        data = response.json()
        keyring.set_password(
            SERVICE,
            server,
            json.dumps(
                {
                    "environment_id": data["environment_id"],
                    "token": data["token"],
                    "project": project,
                }
            ),
        )
    print(f"Paired {label} for {data['member']['name']}.")


def stored_environment(server: str) -> dict[str, str]:
    stored = keyring.get_password(SERVICE, server)
    if not stored:
        raise ValueError("Pair this environment first.")
    try:
        credential = json.loads(stored)
        if not isinstance(credential["token"], str):
            raise TypeError
    except (json.JSONDecodeError, KeyError, TypeError):
        raise ValueError(
            "The stored environment credential is invalid."
        ) from None
    return credential


def heartbeat_payload(share_usage: bool) -> dict[str, Any]:
    usage = {}
    if share_usage:
        try:
            usage = codex_usage()
        except (OSError, RuntimeError):
            usage = {}
    return {
        "capabilities": [
            "codex_app_server",
            "usage_limits",
            "prompt_execution",
        ],
        "usage_sharing": share_usage,
        **usage,
    }


def heartbeat(server: str, share_usage: bool) -> None:
    credential = stored_environment(server)
    response = httpx.post(
        f"{server}/api/agent-environments/heartbeat",
        timeout=15,
        headers={
            "Authorization": f"Bearer {credential['token']}",
            "X-Requested-With": "workspace",
        },
        json=heartbeat_payload(share_usage),
    )
    if not response.is_success:
        raise ValueError("The workspace rejected this environment heartbeat.")
    print("Environment presence and usage updated.")


def websocket_url(server: str) -> str:
    parsed = urlsplit(server)
    return urlunsplit(
        (
            "wss" if parsed.scheme == "https" else "ws",
            parsed.netloc,
            "/api/agent-environments/connect",
            "",
            "",
        )
    )


def serve(server: str, share_usage: bool) -> None:
    credential = stored_environment(server)
    project = credential.get("project")
    if (
        not project
        or not Path(project).is_absolute()
        or not Path(project).is_dir()
    ):
        raise ValueError("Pair again with an available absolute project path.")
    with connect(
        websocket_url(server),
        additional_headers={"Authorization": f"Bearer {credential['token']}"},
        open_timeout=15,
    ) as socket:
        socket.send(
            json.dumps(
                {"type": "heartbeat", "data": heartbeat_payload(share_usage)}
            )
        )
        print("Environment connected. Press Ctrl+C to stop.")
        while True:
            try:
                raw = socket.recv(timeout=300)
            except TimeoutError:
                socket.send(
                    json.dumps(
                        {
                            "type": "heartbeat",
                            "data": heartbeat_payload(share_usage),
                        }
                    )
                )
                continue
            if not isinstance(raw, str):
                continue
            message = json.loads(raw)
            if message.get("type") != "prompt":
                continue
            prompt_id = message.get("prompt_request_id")
            attempt_id = message.get("attempt_id")
            prompt = message.get("prompt")
            permission = message.get("permission_mode")
            if (
                not isinstance(prompt_id, str)
                or not isinstance(attempt_id, str)
                or not isinstance(prompt, str)
                or permission not in {"read_only", "workspace_write"}
            ):
                continue

            def publish(status: str, body: str) -> None:
                socket.send(
                    json.dumps(
                        {
                            "type": "prompt_event",
                            "data": {
                                "event_key": f"run-{uuid4().hex[:16]}",
                                "prompt_request_id": prompt_id,
                                "attempt_id": attempt_id,
                                "status": status,
                                "body": body,
                            },
                        }
                    )
                )

            def request_permission(
                request_key: str,
                kind: str,
                summary: str,
            ) -> str:
                socket.send(
                    json.dumps(
                        {
                            "type": "permission_request",
                            "data": {
                                "event_key": f"permission-{uuid4().hex[:16]}",
                                "prompt_request_id": prompt_id,
                                "attempt_id": attempt_id,
                                "request_key": request_key,
                                "kind": kind,
                                "summary": summary,
                            },
                        }
                    )
                )
                while True:
                    reply = socket.recv()
                    if not isinstance(reply, str):
                        continue
                    payload = json.loads(reply)
                    if (
                        payload.get("type") == "permission_decision"
                        and payload.get("request_key") == request_key
                        and payload.get("decision") in {"accept", "decline"}
                    ):
                        return payload["decision"]
                    if (
                        payload.get("type") == "cancel_prompt"
                        and payload.get("prompt_request_id") == prompt_id
                        and payload.get("attempt_id") == attempt_id
                    ):
                        return "cancel"

            def control() -> str | None:
                try:
                    reply = socket.recv(timeout=0)
                except TimeoutError:
                    return None
                if not isinstance(reply, str):
                    return None
                payload = json.loads(reply)
                if (
                    payload.get("type") == "cancel_prompt"
                    and payload.get("prompt_request_id") == prompt_id
                    and payload.get("attempt_id") == attempt_id
                ):
                    return "cancel"
                return None

            publish("running", "Codex started the approved prompt.")
            try:
                codex_prompt(
                    prompt,
                    project,
                    permission,
                    publish,
                    request_permission,
                    control,
                )
            except (OSError, RuntimeError) as error:
                publish("failed", safe_shared_text(str(error)))
            socket.send(
                json.dumps(
                    {
                        "type": "heartbeat",
                        "data": heartbeat_payload(share_usage),
                    }
                )
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["pair", "heartbeat", "serve"])
    parser.add_argument("--server", required=True, type=server_url)
    parser.add_argument(
        "--label", default=platform.node() or "Codex environment"
    )
    parser.add_argument("--private-usage", action="store_true")
    parser.add_argument("--project")
    args = parser.parse_args()
    try:
        if args.action == "pair":
            if not args.project:
                raise ValueError(
                    "Pairing requires --project with an absolute path."
                )
            project = str(Path(args.project).expanduser().resolve())
            if not Path(project).is_dir():
                raise ValueError("The project path is unavailable.")
            pair(args.server, args.label, project)
            heartbeat(args.server, not args.private_usage)
        elif args.action == "heartbeat":
            heartbeat(args.server, not args.private_usage)
        else:
            serve(args.server, not args.private_usage)
    except (ValueError, KeyringError, httpx.HTTPError, OSError) as error:
        print(str(error))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
