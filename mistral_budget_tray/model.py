"""Usage model and parsing of the console ``billing.budget`` response."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


class UsageParseError(ValueError):
    """The budget payload did not have the expected shape."""


@dataclass(frozen=True)
class Budget:
    """One monthly budget: the percentage of it already consumed."""

    usage_percentage: float
    initial_budget: float
    currency: str
    reset_at: datetime | None

    @property
    def spent(self) -> float:
        return self.initial_budget * self.usage_percentage / 100.0

    @property
    def remaining(self) -> float:
        return max(self.initial_budget - self.spent, 0.0)


@dataclass(frozen=True)
class Usage:
    """Both Mistral plan budgets for the current billing period."""

    api: Budget
    vibe: Budget


def parse_usage(payload: object) -> Usage:
    """Parse a billing.budget envelope into a :class:`Usage`.

    Accepts the full tRPC envelope ``{"result": {"data": {"json": ...}}}``
    as well as the bare inner object, so recorded fixtures and future
    envelope variations both work.
    """
    data = _unwrap(payload)
    if not isinstance(data, dict):
        raise UsageParseError("budget payload is not an object")
    api = _parse_budget(data.get("api_budget"), "api_budget")
    vibe = _parse_budget(data.get("vibe_budget"), "vibe_budget")
    return Usage(api=api, vibe=vibe)


def _unwrap(payload: object) -> object:
    node = payload
    for key in ("result", "data", "json"):
        if isinstance(node, dict) and key in node:
            node = node[key]
    return node


def _parse_budget(payload: object, name: str) -> Budget:
    if not isinstance(payload, dict):
        raise UsageParseError(f"{name} is missing or not an object")
    try:
        pct = float(payload["usage_percentage"])
        total = float(payload["initial_budget"])
    except (KeyError, TypeError, ValueError) as exc:
        raise UsageParseError(f"{name}: missing or invalid field ({exc})") from exc
    currency = str(payload.get("currency") or "USD")
    reset_at = _parse_reset(payload.get("reset_at"))
    if not 0.0 <= pct <= 10_000.0:
        raise UsageParseError(f"{name}: implausible usage_percentage {pct}")
    if total < 0.0:
        raise UsageParseError(f"{name}: negative initial_budget {total}")
    return Budget(
        usage_percentage=pct,
        initial_budget=total,
        currency=currency,
        reset_at=reset_at,
    )


def _parse_reset(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
