from datetime import timedelta
from typing import Literal

from backend.app.models import LocalEnvironment, now

UsageState = Literal[
    "available", "low", "exhausted", "stale", "unknown", "private"
]


def usage_state(environment: LocalEnvironment) -> UsageState:
    if not environment.usage_sharing:
        return "private"
    if environment.usage_checked_at is None or (
        environment.session_remaining is None
        and environment.weekly_remaining is None
    ):
        return "unknown"
    if environment.usage_checked_at < now() - timedelta(minutes=10):
        return "stale"
    remaining = [
        value
        for value in (
            environment.session_remaining,
            environment.weekly_remaining,
        )
        if value is not None
    ]
    lowest = min(remaining)
    if lowest <= 0:
        return "exhausted"
    return "low" if lowest < 20 else "available"
