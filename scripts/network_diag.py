"""Credential-free connectivity diagnostics for the budget endpoint host.

Run from the repo root:

    python3 scripts/network_diag.py        (or: make diagnose)

Stages, each timed and printed as it completes:

    1/5 proxy environment (redacted)
    2/5 DNS resolution
    3/5 TCP connect
    4/5 TLS handshake
    5/5 unauthenticated HTTP status

No credentials are sent at any point. If output stops at a stage, that stage
is where the network path hangs (Ctrl+C exits; timings make it obvious).
"""

from __future__ import annotations

import http.client
import os
import socket
import ssl
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mistral_budget_tray.config import load_config  # noqa: E402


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


def main() -> int:
    config = load_config()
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
        print(
            f"\nAll stages passed (HTTP {status}). The host is reachable.",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
