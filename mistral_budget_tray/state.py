"""Status classification and presentation formatting for a Usage snapshot."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from .model import Budget, Usage


class Status(Enum):
    OK = "ok"
    WARN = "warn"
    CRITICAL = "critical"
    OVER = "over"
    ERROR = "error"


@dataclass(frozen=True)
class DisplayState:
    status: Status
    max_percentage: float


_SYMBOLS = {"USD": "$", "EUR": "\u20ac", "GBP": "\u00a3"}


def classify(usage: Usage, *, warn_pct: float, critical_pct: float) -> DisplayState:
    """Bucket the indicator by the worse of the two budgets."""
    pct = max(usage.api.usage_percentage, usage.vibe.usage_percentage)
    if pct >= 100.0:
        status = Status.OVER
    elif pct >= critical_pct:
        status = Status.CRITICAL
    elif pct >= warn_pct:
        status = Status.WARN
    else:
        status = Status.OK
    return DisplayState(status=status, max_percentage=pct)


def format_amount(budget: Budget) -> str:
    symbol = _SYMBOLS.get(budget.currency.upper(), f"{budget.currency} ")
    return f"{symbol}{budget.spent:.2f} / {symbol}{budget.initial_budget:g}"


def format_budget(name: str, budget: Budget) -> str:
    return f"{name}: {format_amount(budget)} ({budget.usage_percentage:.1f}%)"


def format_reset(usage: Usage, now: datetime) -> str:
    reset = usage.api.reset_at or usage.vibe.reset_at
    if reset is None:
        return "Reset date unknown"
    reset_local = reset.astimezone()
    days = (reset_local - now).days
    date = f"{reset_local:%b} {reset_local.day}"
    if days > 1:
        return f"Resets {date} (in {days} days)"
    if days == 1:
        return f"Resets {date} (tomorrow)"
    if days == 0:
        return f"Resets {date} (today)"
    return f"Reset {date}"
