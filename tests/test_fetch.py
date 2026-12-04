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
    MockUsageProvider,
    UnauthorizedError,
    cookie_permissions_problem,
    resolve_api_key,
)

FIXTURE = Path(__file__).resolve().parent.parent / "data" / "fixtures" / "budget_response.json"


class _Handler(BaseHTTPRequestHandler):
    mode = "ok"  # "ok" | "unauthorized" | "redirect" | "redirect_once"
    hits = 0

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
        if _Handler.mode == "redirect_once" and _Handler.hits == 0:
            _Handler.hits += 1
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
        _Handler.hits = 0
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
            with self.assertRaises(UnauthorizedError) as ctx:
                ConsoleUsageProvider(self.config).fetch()
        self.assertIn("302", str(ctx.exception))

    def test_redirect_falls_through_to_cookie(self) -> None:
        # The bearer attempt 302s; the cookie strategy must still be tried.
        _Handler.mode = "redirect_once"
        with tempfile.TemporaryDirectory() as tmp:
            cookie_file = Path(tmp) / "cookie.txt"
            cookie_file.write_text('Cookie: session=abc123\n', encoding="utf-8")
            config = Config(endpoint=self.config.endpoint, cookie_file=cookie_file)
            env = {config.key_env_var: "dummy-key-value"}
            with mock.patch.dict(os.environ, env, clear=False):
                provider = ConsoleUsageProvider(config)
                results = provider.attempts()
                usage = provider.fetch()
        self.assertEqual(
            [r.strategy for r in results], ["bearer key", "session cookie"]
        )
        self.assertIsNotNone(results[0].error)
        self.assertIn("302", str(results[0].error))
        self.assertIsNone(results[1].error)
        self.assertAlmostEqual(usage.api.initial_budget, 30.0)

    def test_successful_strategy_sticks_for_next_cycle(self) -> None:
        _Handler.mode = "redirect_once"
        with tempfile.TemporaryDirectory() as tmp:
            cookie_file = Path(tmp) / "cookie.txt"
            cookie_file.write_text("session=abc\n", encoding="utf-8")
            config = Config(endpoint=self.config.endpoint, cookie_file=cookie_file)
            env = {config.key_env_var: "dummy-key-value"}
            with mock.patch.dict(os.environ, env, clear=False):
                provider = ConsoleUsageProvider(config)
                provider.fetch()  # bearer 302 -> cookie 200
                _Handler.mode = "ok"
                second = provider.attempts()
        self.assertEqual([r.strategy for r in second], ["session cookie"])
        self.assertIsNone(second[0].error)


class CookieFileParsingTest(unittest.TestCase):
    def _hermetic_config(self, tmp: str, content: str) -> Config:
        cookie_file = Path(tmp) / "cookie.txt"
        cookie_file.write_text(content, encoding="utf-8")
        return Config(
            cookie_file=cookie_file,
            key_dotfile=Path("/nonexistent/for-test/.env"),
        )

    def _strategies_of(self, config: Config) -> list:
        with mock.patch.dict(os.environ, {config.key_env_var: ""}, clear=False):
            return ConsoleUsageProvider(config)._strategies()

    def test_strips_prefix_and_takes_first_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = self._hermetic_config(tmp, "Cookie: a=1; b=2\n\n# stray line\n")
            strategies = self._strategies_of(config)
        self.assertEqual(
            strategies, [("session cookie", {"Cookie": "a=1; b=2"}, None)]
        )

    def test_surrounding_quotes_stripped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = self._hermetic_config(tmp, '"a=1; b=2"\n')
            strategies = self._strategies_of(config)
        self.assertEqual(
            strategies, [("session cookie", {"Cookie": "a=1; b=2"}, None)]
        )

    def test_copy_as_curl_blob(self) -> None:
        blob = (
            "curl 'https://admin.mistral.ai/api/local-trpc/billing.budget' \\\n"
            "  -H 'accept: application/json' \\\n"
            "  -H 'cookie: mstrl_session=abc123; other=dEf' \\\n"
            "  -H 'user-agent: Mozilla/5.0'\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            config = self._hermetic_config(tmp, blob)
            strategies = self._strategies_of(config)
        self.assertEqual(
            strategies,
            [("session cookie", {"Cookie": "mstrl_session=abc123; other=dEf"}, None)],
        )

    def test_empty_file_is_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = self._hermetic_config(tmp, "\n   \n")
            strategies = self._strategies_of(config)
        self.assertEqual(strategies, [])

    def test_truncated_cookie_reports_copy_artifact(self) -> None:
        # The DevTools "…" display truncation makes the value unusable; the
        # probe must report it instead of crashing on latin-1 encoding.
        truncated = "session=" + "x" * 50 + "\u2026" + "tail\n"
        with tempfile.TemporaryDirectory() as tmp:
            config = self._hermetic_config(tmp, truncated)
            provider = ConsoleUsageProvider(config)
            results = provider.attempts()
        self.assertEqual(len(results), 1)
        self.assertIsNone(results[0].usage)
        error = str(results[0].error)
        self.assertIn("non-ASCII", error)
        self.assertIn("position 58", error)


class CookiePermissionsTest(unittest.TestCase):
    def test_tight_file_is_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cookies.txt"
            path.write_text("a=1\n", encoding="utf-8")
            os.chmod(path, 0o600)
            self.assertIsNone(cookie_permissions_problem(path))

    def test_loose_file_is_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cookies.txt"
            path.write_text("a=1\n", encoding="utf-8")
            os.chmod(path, 0o644)
            problem = cookie_permissions_problem(path)
        self.assertIsNotNone(problem)
        self.assertIn("chmod 600", problem)

    def test_missing_file_is_clean(self) -> None:
        self.assertIsNone(cookie_permissions_problem(Path("/nonexistent/cookies.txt")))
        self.assertIsNone(cookie_permissions_problem(None))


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
