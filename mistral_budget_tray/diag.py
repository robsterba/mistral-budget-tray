"""Diagnostics: the auth-strategy probe and the connectivity check.

Run as subcommands of the tray CLI:

    mistral-budget-tray probe       # which auth strategy works?
    mistral-budget-tray diagnose    # is the endpoint host reachable?

Credentials are read by the process itself and never displayed or logged.
"""

from __future__ import annotations

import http.client
import os
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

from .config import Config, default_config_path
from .fetch import (
    ConsoleUsageProvider,
    FetchAttempt,
    cookie_permissions_problem,
    resolve_api_key,
)


def _cookie_status_line(config: Config) -> str:
    if config.cookie_file is None:
        return "[2/2] cookie file: disabled (empty auth.cookie_file in config)"
    if config.cookie_file.is_file():
        line = f"[2/2] cookie file: present at {config.cookie_file}"
        problem = cookie_permissions_problem(config.cookie_file)
        if problem:
            line += f"  WARNING: {problem}"
        return line
    return (
        "[2/2] cookie file: not set up yet "
        f"(paste a session cookie into {config.cookie_file})"
    )


def _attempts_with_deadline(provider: ConsoleUsageProvider, timeout: float) -> dict | None:
    """Run all attempts inline; None means the watchdog deadline was hit."""
    box: dict[str, object] = {}

    def run() -> None:
        try:
            box["attempts"] = provider.attempts()
        except BaseException as exc:  # noqa: BLE001 — surfaced to the caller
            box["error"] = exc

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(timeout=timeout)
    if thread.is_alive():
        return None  # the daemon thread dies with the process
    return box


def run_probe(config: Config) -> int:
    """Find which auth strategy works for the budget endpoint."""
    timeout = config.fetch_timeout_secs
    key, origin = resolve_api_key(config)
    if key:
        print(f"[1/2] API key: found (via {origin})", flush=True)
    else:
        print(
            f"[1/2] API key: NOT found "
            f"(looked in env {config.key_env_var} and file {config.key_dotfile})",
            flush=True,
        )
    print(_cookie_status_line(config), flush=True)

    print(
        f"\nProbing {config.endpoint} (up to {timeout:g}s)…\n"
        "Strategies, in order: bearer key, then session cookie.\n",
        flush=True,
    )
    box = _attempts_with_deadline(ConsoleUsageProvider(config), timeout)

    if box is None:
        print(
            f"RESULT: fetch TIMED OUT after {timeout:g}s — the request never returned.\n"
            "This usually means stuck DNS resolution or a silently dropping\n"
            "firewall on the way to the endpoint host.\n"
            "Run `mistral-budget-tray diagnose` for a staged connectivity check.",
            flush=True,
        )
        return 1

    if "error" in box:
        error = box["error"]
        print(
            f"RESULT: probe failed unexpectedly ({type(error).__name__}: {error})",
            flush=True,
        )
        return 1

    results: list[FetchAttempt] = box.get("attempts", [])
    if not results:
        print(
            "RESULT: no credentials found — nothing to try.\n"
            f"Set the env var {config.key_env_var}, create the dotenv file, or\n"
            "paste a session cookie into the cookie file "
            f"(see {default_config_path()}).",
            flush=True,
        )
        return 1

    for result in results:
        if result.ok:
            print(f"- {result.strategy}: OK", flush=True)
        else:
            print(f"- {result.strategy}: {result.error}", flush=True)

    if results[-1].ok:
        usage = results[-1].usage
        if usage is None:  # pragma: no cover — ok implies usage
            return 1
        print("RESULT: fetch OK", flush=True)
        print(
            f"  API:  {usage.api.usage_percentage:.1f}% of "
            f"{usage.api.currency} {usage.api.initial_budget:g}",
            flush=True,
        )
        print(
            f"  Vibe: {usage.vibe.usage_percentage:.1f}% of "
            f"{usage.vibe.currency} {usage.vibe.initial_budget:g}",
            flush=True,
        )
        if usage.api.reset_at is not None:
            print(f"  resets: {usage.api.reset_at:%Y-%m-%d}", flush=True)
        print(
            f"\nAuthenticated via {results[-1].strategy}; "
            "the indicator can run with no further setup.",
            flush=True,
        )
        return 0

    print("\nRESULT: no strategy succeeded.", flush=True)
    print(
        "Hints:\n"
        "- A redirect or 401/403 on the bearer key is expected if the plan key\n"
        "  isn't accepted for this endpoint.\n"
        "- If the cookie failed too: re-copy it fresh (session cookies expire),\n"
        "  from a request to admin.mistral.ai — the same host as the endpoint —\n"
        "  in DevTools -> Network -> Request Headers. Paste only the raw header\n"
        "  value on a single line, and protect the file (chmod 600).\n"
        f"- Endpoint and strategy details are configurable in {default_config_path()}.",
        flush=True,
    )
    return 1


def _redact(url: str) -> str:
    parts = url.split("://", 1)
    tail = parts[-1]
    if "@" in tail:
        tail = tail.split("@", 1)[1]
    scheme = parts[0] if len(parts) == 2 else ""
    return f"{scheme}://{tail}" if scheme else tail


def _proxy_report() -> str:
    found = []
    for name, value in os.environ.items():
        if name.lower() in {"http_proxy", "https_proxy", "all_proxy"}:
            found.append(f"{name}={_redact(value)}")
    if not found:
        return "none"
    return "  ".join(found)


def _ok(stage: str, t0: float, detail: str) -> None:
    print(f"[ok]   {stage}: {detail} ({time.monotonic() - t0:.2f}s)", flush=True)


def _fail(stage: str, t0: float, exc: BaseException) -> None:
    print(
        f"[FAIL] {stage}: {type(exc).__name__}: {exc} "
        f"({time.monotonic() - t0:.2f}s)",
        flush=True,
    )


def run_diagnose(config: Config) -> int:
    """Credential-free, staged connectivity check with timings."""
    parsed = urlsplit(config.endpoint)
    host = parsed.hostname or ""
    port = parsed.port or 443
    path = parsed.path or "/"

    print(f"target: {host}:{port}", flush=True)
    print(f"proxy:  {_proxy_report()}", flush=True)

    t0 = time.monotonic()
    try:
        addr = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)[0][4][0]
    except OSError as exc:
        _fail("2/5 DNS", t0, exc)
        return 1
    _ok("2/5 DNS", t0, f"resolves to {addr}")

    t0 = time.monotonic()
    try:
        sock = socket.create_connection((host, port), timeout=10)
    except OSError as exc:
        _fail("3/5 TCP", t0, exc)
        return 1
    _ok("3/5 TCP", t0, f"connected to {host}:{port}")

    context = ssl.create_default_context()
    t0 = time.monotonic()
    try:
        tls = context.wrap_socket(sock, server_hostname=host)
    except (ssl.SSLError, OSError) as exc:
        _fail("4/5 TLS", t0, exc)
        return 1
    cipher = tls.cipher()[0] if tls.cipher() else "unknown cipher"
    _ok("4/5 TLS", t0, f"{tls.version()} via {cipher}")
    tls.close()

    t0 = time.monotonic()
    try:
        conn = http.client.HTTPSConnection(host, port, timeout=10, context=context)
        conn.request("GET", path)
        response = conn.getresponse()
        status = response.status
        location = response.getheader("Location")
        response.read(2048)
        conn.close()
    except OSError as exc:
        _fail("5/5 HTTP", t0, exc)
        return 1
    detail = f"status {status} (no credentials sent)"
    if location:
        shown = location if len(location) <= 100 else location[:100] + "..."
        detail += f" -> {shown}"
    _ok("5/5 HTTP", t0, detail)

    if status in (401, 403):
        print(
            "\nAll stages passed. The host is reachable and the endpoint responds;\n"
            "any remaining fetch failure is about credentials, not connectivity.",
            flush=True,
        )
    else:
        print(f"\nAll stages passed (HTTP {status}). The host is reachable.", flush=True)
    return 0
