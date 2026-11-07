"""Tests for status classification and formatting."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from mistral_budget_tray.model import Budget, Usage
from mistral_budget_tray.state import (
    Status,
    classify,
    format_budget,
    format_reset,
)


def make_usage(api_pct: float, vibe_pct: float = 0.0) -> Usage:
    return Usage(
        api=Budget(api_pct, 30.0, "USD", None),
        vibe=Budget(vibe_pct, 300.0, "USD", None),
    )


class ClassifyTest(unittest.TestCase):
    KWARGS = {"warn_pct": 70.0, "critical_pct": 90.0}

    def test_buckets(self) -> None:
        cases = [
            (0.0, Status.OK),
            (69.9, Status.OK),
            (70.0, Status.WARN),
            (89.9, Status.WARN),
            (90.0, Status.CRITICAL),
            (99.9, Status.CRITICAL),
            (100.0, Status.OVER),
            (250.0, Status.OVER),
        ]
        for pct, expected in cases:
            with self.subTest(pct=pct):
                state = classify(make_usage(pct), **self.KWARGS)
                self.assertEqual(state.status, expected)
                self.assertAlmostEqual(state.max_percentage, pct)

    def test_the_worse_budget_drives_the_state(self) -> None:
        state = classify(make_usage(api_pct=10.0, vibe_pct=75.0), **self.KWARGS)
        self.assertEqual(state.status, Status.WARN)


class FormatTest(unittest.TestCase):
    def test_budget_line(self) -> None:
        budget = Budget(24.805572066666667, 30.0, "USD", None)
        self.assertEqual(format_budget("API", budget), "API: $7.44 / $30 (24.8%)")

    def test_unknown_currency_prefixed(self) -> None:
        budget = Budget(10.0, 25.0, "JPY", None)
        self.assertEqual(format_budget("Vibe", budget), "Vibe: JPY 2.50 / JPY 25 (10.0%)")

    def test_reset_line_future(self) -> None:
        now = datetime(2026, 11, 14, 12, 0).astimezone()
        reset = now + timedelta(days=17)
        usage = Usage(
            api=Budget(10.0, 30.0, "USD", reset),
            vibe=Budget(1.0, 300.0, "USD", reset),
        )
        line = format_reset(usage, now)
        self.assertTrue(line.startswith("Resets "))
        self.assertIn("(in 17 days)", line)

    def test_reset_line_missing(self) -> None:
        usage = make_usage(10.0)
        self.assertEqual(format_reset(usage, datetime.now().astimezone()), "Reset date unknown")


if __name__ == "__main__":
    unittest.main()
