"""Tests for parsing the console billing.budget envelope."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from mistral_budget_tray.model import UsageParseError, parse_usage

FIXTURE = Path(__file__).resolve().parent.parent / "data" / "fixtures" / "budget_response.json"


class ParseUsageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.envelope = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_captured_envelope(self) -> None:
        usage = parse_usage(self.envelope)
        self.assertAlmostEqual(usage.api.usage_percentage, 24.805572066666667)
        self.assertEqual(usage.api.initial_budget, 30.0)
        self.assertEqual(usage.api.currency, "USD")
        self.assertAlmostEqual(usage.api.spent, 7.441671, places=5)
        self.assertAlmostEqual(usage.api.remaining, 22.558329, places=5)
        self.assertAlmostEqual(usage.vibe.usage_percentage, 1.5963447033333333)
        self.assertAlmostEqual(usage.vibe.spent, 4.789034, places=5)
        self.assertEqual(
            usage.api.reset_at, datetime(2026, 12, 1, tzinfo=timezone.utc)
        )

    def test_bare_inner_object_accepted(self) -> None:
        inner = self.envelope["result"]["data"]["json"]
        usage = parse_usage(inner)
        self.assertAlmostEqual(usage.api.initial_budget, 30.0)

    def test_bad_shapes_raise(self) -> None:
        candidates = [
            None,
            [],
            {},
            {"result": {"data": {"json": {"api_budget": {}}}}},
            {"api_budget": "nope", "vibe_budget": {}},
        ]
        for bad in candidates:
            with self.assertRaises(UsageParseError):
                parse_usage(bad)

    def test_implausible_percentage_rejected(self) -> None:
        payload = {
            "api_budget": {
                "usage_percentage": 50_000.0,
                "initial_budget": 30,
                "currency": "USD",
            },
            "vibe_budget": {
                "usage_percentage": 1.0,
                "initial_budget": 300,
                "currency": "USD",
            },
        }
        with self.assertRaises(UsageParseError):
            parse_usage(payload)

    def test_malformed_reset_date_is_tolerated(self) -> None:
        payload = {
            "api_budget": {
                "usage_percentage": 10.0,
                "initial_budget": 30,
                "currency": "USD",
                "reset_at": "not-a-date",
            },
            "vibe_budget": {
                "usage_percentage": 5.0,
                "initial_budget": 300,
                "currency": "USD",
            },
        }
        usage = parse_usage(payload)
        self.assertIsNone(usage.api.reset_at)


if __name__ == "__main__":
    unittest.main()
