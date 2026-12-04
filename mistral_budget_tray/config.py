"""Configuration: defaults, TOML overrides, and validation."""

from __future__ import annotations

import os
import tomllib
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "mistral-budget-tray"

DEFAULT_ENDPOINT = "https://admin.mistral.ai/api/local-trpc/billing.budget"
DEFAULT_TRPC_INPUT = '{"json":null,"meta":{"values":["undefined"],"v":1}}'
DEFAULT_CONSOLE_URL = "https://admin.mistral.ai/subscription"

_MAX_INTERVAL_SECS = 86_400
_MIN_INTERVAL_SECS = 10
_MIN_FETCH_TIMEOUT_SECS = 15
_MAX_FETCH_TIMEOUT_SECS = 300


class ConfigError(ValueError):
    """The configuration file could not be loaded."""


def _config_base() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return Path(xdg).expanduser() if xdg else Path.home() / ".config"


def default_config_path() -> Path:
    return _config_base() / APP_NAME / "config.toml"


def default_cookie_file_path() -> Path:
    return _config_base() / APP_NAME / "cookies.txt"


@dataclass(frozen=True)
class Config:
    refresh_interval_secs: float = 300.0
    fetch_timeout_secs: float = 30.0
    warn_pct: float = 70.0
    critical_pct: float = 90.0
    key_env_var: str = "MISTRAL_API_KEY"
    key_dotfile: Path = Path.home() / ".vibe" / ".env"
    endpoint: str = DEFAULT_ENDPOINT
    trpc_input: str = DEFAULT_TRPC_INPUT
    console_url: str = DEFAULT_CONSOLE_URL
    cookie_file: Path | None = None  # loader default: default_cookie_file_path()

    @property
    def request_url(self) -> str:
        return f"{self.endpoint}?input={urllib.parse.quote(self.trpc_input, safe='')}"


def load_config(path: Path | None = None) -> Config:
    path = path or default_config_path()
    overrides: dict = {}
    if path.is_file():
        try:
            with path.open("rb") as fh:
                overrides = tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{path}: invalid TOML ({exc})") from exc
    return from_overrides(overrides)


def from_overrides(raw: dict) -> Config:
    if not isinstance(raw, dict):
        raise ConfigError("configuration must be a table")
    general = _section(raw, "general")
    thresholds = _section(raw, "thresholds")
    auth = _section(raw, "auth")

    endpoint = _str(general, "endpoint", DEFAULT_ENDPOINT)
    if not endpoint.startswith("https://"):
        raise ConfigError("general.endpoint must start with https://")
    console_url = _str(general, "console_url", DEFAULT_CONSOLE_URL)
    if not console_url.startswith("https://"):
        raise ConfigError("general.console_url must start with https://")
    trpc_input = _str(general, "trpc_input", DEFAULT_TRPC_INPUT)
    if not trpc_input:
        raise ConfigError("general.trpc_input must be a non-empty string")

    interval = _float(general, "refresh_interval_secs", 300.0)
    if not _MIN_INTERVAL_SECS <= interval <= _MAX_INTERVAL_SECS:
        raise ConfigError(
            f"general.refresh_interval_secs must be between "
            f"{_MIN_INTERVAL_SECS} and {_MAX_INTERVAL_SECS}"
        )
    fetch_timeout = _float(general, "fetch_timeout_secs", 30.0)
    if not _MIN_FETCH_TIMEOUT_SECS <= fetch_timeout <= _MAX_FETCH_TIMEOUT_SECS:
        raise ConfigError(
            f"general.fetch_timeout_secs must be between "
            f"{_MIN_FETCH_TIMEOUT_SECS} and {_MAX_FETCH_TIMEOUT_SECS}"
        )
    warn_pct = _float(thresholds, "warn_pct", 70.0)
    critical_pct = _float(thresholds, "critical_pct", 90.0)
    if not 0.0 <= warn_pct < critical_pct <= 100.0:
        raise ConfigError("thresholds require 0 <= warn_pct < critical_pct <= 100")

    return Config(
        refresh_interval_secs=interval,
        fetch_timeout_secs=fetch_timeout,
        warn_pct=warn_pct,
        critical_pct=critical_pct,
        key_env_var=_str(auth, "key_env_var", "MISTRAL_API_KEY"),
        key_dotfile=Path(
            _str(auth, "key_dotfile", str(Path.home() / ".vibe" / ".env"))
        ).expanduser(),
        endpoint=endpoint,
        trpc_input=trpc_input,
        console_url=console_url,
        cookie_file=_optional_path(auth, "cookie_file", default_cookie_file_path()),
    )


def _section(raw: dict, name: str) -> dict:
    value = raw.get(name, {})
    if not isinstance(value, dict):
        raise ConfigError(f"[{name}] must be a table")
    return value


def _str(section: dict, key: str, default: str) -> str:
    value = section.get(key, default)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{key} must be a non-empty string")
    return value


def _float(section: dict, key: str, default: float) -> float:
    value = section.get(key, default)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ConfigError(f"{key} must be a number")
    return float(value)


def _optional_path(section: dict, key: str, default: Path | None) -> Path | None:
    if key not in section:
        return default
    value = section[key]
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ConfigError(f"{key} must be a path string")
    return Path(value).expanduser()
