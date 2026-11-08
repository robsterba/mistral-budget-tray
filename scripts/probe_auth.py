"""Local probe: find which auth strategy works for the budget endpoint.

Run from the repo root:

    python3 scripts/probe_auth.py        (or: make probe)

Prints the outcome of each auth strategy in order (bearer key, then session
cookie if configured), then the result. The API key and cookie are read by the
process itself and never displayed or logged. A hung network call is killed by
a watchdog after the configured timeout instead of wedging the probe.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mistral_budget_tray.config import default_config_path, load_config  # noqa: E402
from mistral_budget_tray.fetch import (  # noqa: E402
    ConsoleUsageProvider,
    FetchAttempt,
    resolve_api_key,
)


def _attempts_with_deadline(provider, timeout: float) -> dict | None:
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


def main() -> int:
    config = load_config()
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
    if config.cookie_file is not None:
        status = "present" if config.cookie_file.is_file() else "configured but MISSING"
        print(f"[2/2] cookie file: {status} at {config.cookie_file}", flush=True)
    else:
        print("[2/2] cookie file: not configured", flush=True)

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
            "Run `make diagnose` for a staged connectivity check with timings.",
            flush=True,
        )
        return 1

    if "error" in box:
        error = box["error"]
        print(
            f"RESULT: probe failed unexpectedly "
            f"({type(error).__name__}: {error})",
            flush=True,
        )
        return 1

    results: list[FetchAttempt] = box.get("attempts", [])
    if not results:
        print(
            "RESULT: no credentials found — nothing to try.\n"
            f"Set the env var {config.key_env_var}, create the dotenv file, or\n"
            f"configure auth.cookie_file in {default_config_path()}.",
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


if __name__ == "__main__":
    raise SystemExit(main())
