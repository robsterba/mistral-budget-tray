"""Tests for the fetch layer, using a local HTTP server (no external network)."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from mistral_budget_tray.config import Config
from mistral_budget_tray.fetch import (
    ConsoleUsageProvider,
    FetchError,
    MockUsageProvider,
    UnauthorizedError,
    resolve_api_key,
)

FIXTURE = Path(__file__).resolve().parent.parent / "data" / "fixtures" / "budget_response.json"


class _Handler(BaseHTTPRequestHandler):
    mode = "ok"  # "ok" | "unauthorized" | "redirect"

    def do_GET(self) -> None:  # noqa: N802 — http.server API
        if _Handler.mode == "unauthorized":
            self.send_response(401)
            self.end_headers()
            return
        if _Handler.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "/login")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(FIXTURE.read_bytes()[: 1 << 20])

    def log_message(self, *args: object) -> None:  # keep test output clean
        pass


class ConsoleUsageProviderTest(unittest.TestCase):
    def setUp(self) -> None:
        _Handler.mode = "ok"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.config = Config(endpoint=f"http://127.0.0.1:{self.server.server_port}/api/local-trpc/billing.budget")

    def test_fetch_with_bearer_key(self) -> None:
        env = {self.config.key_env_var: "dummy-key-value"}
        with mock.patch.dict(os.environ, env, clear=False):
            usage = ConsoleUsageProvider(self.config).fetch()
        self.assertAlmostEqual(usage.api.initial_budget, 30.0)
        self.assertAlmostEqual(usage.vibe.initial_budget, 300.0)

    def test_unauthorized_raises(self) -> None:
        _Handler.mode = "unauthorized"
        env = {self.config.key_env_var: "dummy-key-value"}
        with mock.patch.dict(os.environ, env, clear=False):
            with self.assertRaises(UnauthorizedError):
                ConsoleUsageProvider(self.config).fetch()

    def test_no_credentials_configured(self) -> None:
        # Point the dotfile at a nonexistent path so the test is hermetic
        # (a real ~/.vibe/.env in the environment must not leak in).
        config = Config(
            endpoint=self.config.endpoint,
            key_dotfile=Path("/nonexistent/for-test/.env"),
        )
        with mock.patch.dict(os.environ, {config.key_env_var: ""}, clear=False):
            with self.assertRaises(UnauthorizedError):
                ConsoleUsageProvider(config).fetch()

    def test_redirect_is_not_followed(self) -> None:
        _Handler.mode = "redirect"
        env = {self.config.key_env_var: "dummy-key-value"}
        with mock.patch.dict(os.environ, env, clear=False):
            with self.assertRaises(FetchError) as ctx:
                ConsoleUsageProvider(self.config).fetch()
        self.assertIn("302", str(ctx.exception))


class ResolveApiKeyTest(unittest.TestCase):
    def test_env_var_wins(self) -> None:
        with mock.patch.dict(os.environ, {"MISTRAL_API_KEY": "abc"}, clear=False):
            key, origin = resolve_api_key(Config())
        self.assertEqual(key, "abc")
        self.assertEqual(origin, "env")

    def test_dotfile_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dotfile = Path(tmp) / ".env"
            dotfile.write_text(
                '# comment\nOTHER=x\nMISTRAL_API_KEY="quoted-key"\n',
                encoding="utf-8",
            )
            config = Config(key_dotfile=dotfile)
            with mock.patch.dict(os.environ, {"MISTRAL_API_KEY": ""}, clear=False):
                key, origin = resolve_api_key(config)
        self.assertEqual(key, "quoted-key")
        self.assertEqual(origin, "dotfile")

    def test_missing_everywhere(self) -> None:
        with mock.patch.dict(os.environ, {"MISTRAL_API_KEY": ""}, clear=False):
            config = Config(key_dotfile=Path("/nonexistent/ vault/.env"))
            key, origin = resolve_api_key(config)
        self.assertIsNone(key)
        self.assertEqual(origin, "none")


class MockProviderTest(unittest.TestCase):
    def test_cycles_through_steps(self) -> None:
        provider = MockUsageProvider(start_index=0, steps=(5.0, 71.0, 104.0))
        percentages = [provider.fetch().api.usage_percentage for _ in range(4)]
        self.assertEqual(percentages, [5.0, 71.0, 104.0, 5.0])

    def test_reset_date_in_future(self) -> None:
        usage = MockUsageProvider().fetch()
        self.assertIsNotNone(usage.api.reset_at)
        self.assertGreater(usage.api.reset_at.year, 2020)


if __name__ == "__main__":
    unittest.main()
