"""Pair a local Codex environment and report normalized usage."""

import argparse
import json
import platform
import queue
import subprocess
import threading
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import keyring
from keyring.errors import KeyringError

from backend.connector import server_url

SERVICE = "team-workspace-environment"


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
    process = subprocess.Popen(
        ["codex", "app-server", "--stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    )
    stdin = process.stdin
    stdout = process.stdout
    if stdin is None or stdout is None:
        process.kill()
        raise RuntimeError("Codex App Server did not open stdio.")
    responses: queue.Queue[str] = queue.Queue()

    def read_stdout() -> None:
        for line in stdout:
            responses.put(line)

    threading.Thread(target=read_stdout, daemon=True).start()

    def send(payload: dict[str, Any]) -> None:
        stdin.write(json.dumps(payload, separators=(",", ":")) + "\n")
        stdin.flush()

    def receive(request_id: int) -> dict[str, Any]:
        while True:
            try:
                message = json.loads(responses.get(timeout=timeout))
            except (queue.Empty, json.JSONDecodeError):
                raise RuntimeError(
                    "Codex App Server did not answer."
                ) from None
            if message.get("id") != request_id:
                continue
            if message.get("error"):
                raise RuntimeError("Codex App Server rejected usage access.")
            result = message.get("result")
            if not isinstance(result, dict):
                raise RuntimeError("Codex App Server returned invalid usage.")
            return result

    try:
        send(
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
        receive(1)
        send({"method": "initialized"})
        send({"id": 2, "method": "account/rateLimits/read", "params": {}})
        return normalize_usage(receive(2))
    finally:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()


def system_platform() -> str:
    name = platform.system().lower()
    if name == "windows":
        return "windows"
    if name == "linux":
        return "linux"
    raise ValueError("The local environment currently supports Windows only.")


def pair(server: str, label: str) -> None:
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
                }
            ),
        )
    print(f"Paired {label} for {data['member']['name']}.")


def heartbeat(server: str, share_usage: bool) -> None:
    stored = keyring.get_password(SERVICE, server)
    if not stored:
        raise ValueError("Pair this environment first.")
    try:
        credential = json.loads(stored)
        token = credential["token"]
    except (json.JSONDecodeError, KeyError, TypeError):
        raise ValueError(
            "The stored environment credential is invalid."
        ) from None
    usage = {}
    if share_usage:
        try:
            usage = codex_usage()
        except (OSError, RuntimeError):
            usage = {}
    response = httpx.post(
        f"{server}/api/agent-environments/heartbeat",
        timeout=15,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Requested-With": "workspace",
        },
        json={
            "capabilities": ["codex_app_server", "usage_limits"],
            "usage_sharing": share_usage,
            **usage,
        },
    )
    if not response.is_success:
        raise ValueError("The workspace rejected this environment heartbeat.")
    print("Environment presence and usage updated.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["pair", "heartbeat"])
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
    except (ValueError, KeyringError, httpx.HTTPError) as error:
        print(str(error))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
