"""Usage providers: the console endpoint, a mock provider for development."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from .config import Config
from .model import Budget, Usage, parse_usage

_USER_AGENT = "mistral-budget-tray/0.1"
_MAX_BODY_BYTES = 1_048_576


class FetchError(RuntimeError):
    """Fetching usage failed (network, HTTP, or parsing)."""


class UnauthorizedError(FetchError):
    """The endpoint rejected the credentials, or none were configured."""


class UsageProvider(Protocol):
    def fetch(self) -> Usage: ...


def resolve_api_key(config: Config) -> tuple[str | None, str]:
    """Locate the API key: configured env var, else the dotenv key file.

    Returns ``(key, origin)`` with origin in {"env", "dotfile", "none"}.
    The value itself is never logged or printed.
    """
    value = os.environ.get(config.key_env_var)
    if value and value.strip():
        return value.strip(), "env"
    try:
        lines = config.key_dotfile.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None, "none"
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        name, sep, raw = stripped.partition("=")
        if sep and name.strip() == config.key_env_var:
            clean = raw.strip().strip('"').strip("'")
            if clean:
                return clean, "dotfile"
    return None, "none"


def _read_cookie_file(path: Path | None) -> str | None:
    """Read a pasted raw Cookie header, tolerating common copy quirks."""
    if path is None:
        return None
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None
    value = ""
    for line in raw.splitlines():  # an HTTP header cannot span lines
        stripped = line.strip()
        if stripped:
            value = stripped
            break
    if not value:
        return None
    if value.lower().startswith("cookie:"):
        value = value[len("cookie:"):].strip()
    value = value.strip('"').strip("'").strip()
    return value or None


def _location_of(error: urllib.error.HTTPError) -> str:
    location = error.headers.get("Location") if error.headers else None
    if not location:
        return "elsewhere"
    return location if len(location) <= 100 else location[:100] + "..."



class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Treat 3xx as terminal: an API endpoint redirecting means the
    credentials did not take, and following it would parse a login page."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102,ARG002
        return None


_OPENER = urllib.request.build_opener(_NoRedirectHandler())


@dataclass(frozen=True)
class FetchAttempt:
    """Outcome of one auth strategy against the budget endpoint."""

    strategy: str
    usage: Usage | None
    error: FetchError | None

    @property
    def ok(self) -> bool:
        return self.usage is not None


class ConsoleUsageProvider:
    """Fetches the console ``billing.budget`` tRPC endpoint.

    Auth strategies are tried in order: Bearer API key first, then a pasted
    session cookie file if one is configured. The first accepted strategy
    wins. Missing or rejected credentials (401/403, or a 3xx redirect) fall
    through to the next strategy; other HTTP statuses are terminal.
    """

    def __init__(self, config: Config) -> None:
        self._config = config

    def _strategies(self) -> list[tuple[str, dict[str, str]]]:
        strategies: list[tuple[str, dict[str, str]]] = []
        key, _origin = resolve_api_key(self._config)
        if key:
            strategies.append(("bearer key", {"Authorization": f"Bearer {key}"}))
        cookie = _read_cookie_file(self._config.cookie_file)
        if cookie:
            strategies.append(("session cookie", {"Cookie": cookie}))
        return strategies

    def attempts(self) -> list[FetchAttempt]:
        """Try each auth strategy in order; stop at the first success."""
        results: list[FetchAttempt] = []
        for name, headers in self._strategies():
            try:
                usage = self._fetch_with(headers)
            except FetchError as exc:
                results.append(FetchAttempt(strategy=name, usage=None, error=exc))
                continue
            results.append(FetchAttempt(strategy=name, usage=usage, error=None))
            break
        return results

    def fetch(self) -> Usage:
        results = self.attempts()
        for result in results:
            if result.usage is not None:
                return result.usage
        if results:
            assert results[-1].error is not None  # only stored on failures
            raise results[-1].error
        raise UnauthorizedError(
            f"no credentials found "
            f"(env {self._config.key_env_var}, file {self._config.key_dotfile}, "
            f"no cookie configured)"
        )

    def _fetch_with(self, headers: dict[str, str]) -> Usage:
        request = urllib.request.Request(self._config.request_url, method="GET")
        for name, value in headers.items():
            request.add_header(name, value)
        request.add_header("Accept", "application/json")
        request.add_header("User-Agent", _USER_AGENT)
        try:
            with _OPENER.open(request, timeout=15) as response:
                body = response.read(_MAX_BODY_BYTES)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise UnauthorizedError(f"HTTP {exc.code}: credentials rejected") from exc
            if 300 <= exc.code < 400:
                # A redirect from a JSON API is the unauthenticated experience;
                # treat it as a credentials rejection so the next strategy runs.
                raise UnauthorizedError(
                    f"HTTP {exc.code}: redirected to {_location_of(exc)}"
                ) from exc
            raise FetchError(f"HTTP {exc.code} from budget endpoint") from exc
        except urllib.error.URLError as exc:
            raise FetchError(f"network error: {exc.reason}") from exc
        except TimeoutError as exc:
            raise FetchError("request timed out") from exc
        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise FetchError("response is not valid JSON") from exc
        return parse_usage(payload)


def _next_month_start(now: datetime | None = None) -> datetime:
    today = now or datetime.now(timezone.utc)
    year = today.year + (1 if today.month == 12 else 0)
    month = today.month % 12 + 1
    return datetime(year, month, 1, tzinfo=timezone.utc)


class MockUsageProvider:
    """Synthetic data cycling through the display states (development)."""

    DEFAULT_STEPS = (5.0, 40.0, 71.0, 92.0, 104.0, 99.0, 60.5, 12.25)

    def __init__(self, start_index: int = 0, steps: tuple[float, ...] | None = None) -> None:
        self._steps = steps or self.DEFAULT_STEPS
        self._index = start_index % len(self._steps)

    def fetch(self) -> Usage:
        api_pct = self._steps[self._index]
        self._index = (self._index + 1) % len(self._steps)
        reset_at = _next_month_start()
        api = Budget(
            usage_percentage=api_pct,
            initial_budget=30.0,
            currency="USD",
            reset_at=reset_at,
        )
        vibe = Budget(
            usage_percentage=api_pct / 10.0,
            initial_budget=300.0,
            currency="USD",
            reset_at=reset_at,
        )
        return Usage(api=api, vibe=vibe)
