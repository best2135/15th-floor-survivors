"""Pair this computer and report normalized Codex usage to the team."""

import argparse
import json
import platform
import queue
import subprocess
import threading
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import keyring
from keyring.errors import KeyringError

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
                        "name": "team-workspace-usage",
                        "title": "Team workspace usage",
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

    def response(
        self,
        request_id: int,
        method: str | None = None,
    ) -> dict[str, Any]:
        if method:
            self.send({"id": request_id, "method": method, "params": {}})
        while True:
            try:
                message = self.messages.get(timeout=self.timeout)
            except queue.Empty:
                raise RuntimeError(
                    "Codex App Server did not answer."
                ) from None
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


def system_platform() -> str:
    name = platform.system().lower()
    if name in {"windows", "linux"}:
        return name
    raise ValueError("The usage reporter supports Windows and Linux.")


def pair(server: str, label: str) -> None:
    code = input("Pairing code: ").strip()
    with httpx.Client(
        base_url=server,
        timeout=15,
        headers={"X-Requested-With": "workspace"},
    ) as client:
        response = client.post(
            "/api/agent-environments/pair",
            json={
                "code": code,
                "environment_id": str(uuid4()),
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
                }
            ),
        )
    print(f"Paired usage for {data['member']['name']}.")


def stored_environment(server: str) -> dict[str, str]:
    stored = keyring.get_password(SERVICE, server)
    if not stored:
        raise ValueError("Pair this usage reporter first.")
    try:
        credential = json.loads(stored)
        if not isinstance(credential["token"], str):
            raise TypeError
    except (json.JSONDecodeError, KeyError, TypeError):
        raise ValueError("The stored usage credential is invalid.") from None
    return credential


def heartbeat_payload(share_usage: bool) -> dict[str, Any]:
    usage = {}
    if share_usage:
        try:
            usage = codex_usage()
        except (OSError, RuntimeError):
            usage = {}
    return {
        "capabilities": ["usage_limits"],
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
        raise ValueError("The workspace rejected this usage report.")


def watch(server: str, share_usage: bool) -> None:
    print("Sharing presence and normalized usage. Press Ctrl+C to stop.")
    while True:
        heartbeat(server, share_usage)
        time.sleep(300)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["pair", "heartbeat", "watch"])
    parser.add_argument("--server", required=True, type=server_url)
    parser.add_argument(
        "--label", default=platform.node() or "Codex environment"
    )
    parser.add_argument("--private-usage", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "pair":
            pair(args.server, args.label)
            heartbeat(args.server, not args.private_usage)
        elif args.action == "heartbeat":
            heartbeat(args.server, not args.private_usage)
        else:
            watch(args.server, not args.private_usage)
    except (ValueError, KeyringError, httpx.HTTPError, OSError) as error:
        print(str(error))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
