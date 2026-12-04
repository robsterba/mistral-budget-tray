"""Tests for configuration loading and validation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mistral_budget_tray.config import (
    Config,
    ConfigError,
    default_cookie_file_path,
    from_overrides,
    load_config,
)

TOML = """
[general]
refresh_interval_secs = 60
console_url = "https://example.invalid/usage"

[thresholds]
warn_pct = 50.0
critical_pct = 85.0

[auth]
key_env_var = "MISTRAL_API_KEY"
cookie_file = "/tmp/does-not-matter.txt"
"""


class ConfigTest(unittest.TestCase):
    def test_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope.toml"
            config = load_config(missing)
        # The loader applies environment defaults (standard cookie path);
        # direct Config() construction stays credential-free.
        self.assertEqual(config, Config(cookie_file=default_cookie_file_path()))

    def test_cookie_file_defaults_to_standard_path(self) -> None:
        self.assertEqual(from_overrides({}).cookie_file, default_cookie_file_path())

    def test_cookie_file_can_be_opted_out(self) -> None:
        config = from_overrides({"auth": {"cookie_file": ""}})
        self.assertIsNone(config.cookie_file)

    def test_request_url_encodes_trpc_input(self) -> None:
        url = Config().request_url
        self.assertTrue(url.startswith("https://admin.mistral.ai/api/local-trpc/billing.budget?input="))
        self.assertIn("%7B%22json%22%3Anull", url)

    def test_override_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(TOML, encoding="utf-8")
            config = load_config(path)
        self.assertEqual(config.refresh_interval_secs, 60.0)
        self.assertEqual(config.warn_pct, 50.0)
        self.assertEqual(config.critical_pct, 85.0)
        self.assertEqual(config.console_url, "https://example.invalid/usage")
        self.assertEqual(config.cookie_file, Path("/tmp/does-not-matter.txt"))

    def test_invalid_toml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text("this is ] not [ toml", encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(path)

    def test_thresholds_must_be_ordered(self) -> None:
        bad = {"thresholds": {"warn_pct": 95.0, "critical_pct": 90.0}}
        with self.assertRaises(ConfigError):
            from_overrides(bad)

    def test_endpoint_must_be_https(self) -> None:
        with self.assertRaises(ConfigError):
            from_overrides({"general": {"endpoint": "http://insecure.example/budget"}})

    def test_interval_must_be_sane(self) -> None:
        too_small = {"general": {"refresh_interval_secs": 1}}
        with self.assertRaises(ConfigError):
            from_overrides(too_small)

    def test_fetch_timeout_must_be_sane(self) -> None:
        too_small = {"general": {"fetch_timeout_secs": 1}}
        with self.assertRaises(ConfigError):
            from_overrides(too_small)
        too_big = {"general": {"fetch_timeout_secs": 10_000}}
        with self.assertRaises(ConfigError):
            from_overrides(too_big)


if __name__ == "__main__":
    unittest.main()
