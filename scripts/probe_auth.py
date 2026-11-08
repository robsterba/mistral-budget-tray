"""Local probe: find which auth strategy works for the budget endpoint.

Run from the repo root:

    python3 scripts/probe_auth.py        (or: make probe)

Prints outcomes only. The API key is read from the configured env var or the
dotenv key file and is never displayed or logged. If the network call hangs
past the configured timeout, the watchdog reports it instead of wedging.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mistral_budget_tray.config import default_config_path, load_config  # noqa: E402
from mistral_budget_tray.fetch import (  # noqa: E402
    ConsoleUsageProvider,
    FetchError,
    resolve_api_key,
)


def _fetch_with_deadline(provider, timeout: float):
    """Run fetch() behind a hard watchdog; DNS resolution can hang forever."""
    box: dict[str, object] = {}

    def run() -> None:
        try:
            box["usage"] = provider.fetch()
        except BaseException as exc:  # noqa: BLE001 — surfaced to the caller
            box["error"] = exc

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(timeout=timeout)
    if thread.is_alive():
        return None, None  # timed out; the daemon thread dies with the process
    if "usage" in box:
        return box["usage"], None
    return None, box.get("error")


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
        print(f"[2/2] cookie file: configured at {config.cookie_file}", flush=True)
    else:
        print("[2/2] cookie file: not configured", flush=True)

    print(f"\nProbing {config.endpoint} (up to {timeout:g}s) …", flush=True)
    usage, error = _fetch_with_deadline(ConsoleUsageProvider(config), timeout)

    if usage is None and error is None:
        print(
            f"RESULT: fetch TIMED OUT after {timeout:g}s — the request never returned.\n"
            "This usually means stuck DNS resolution or a silently dropping\n"
            "firewall on the way to the endpoint host.\n"
            "Run `make diagnose` for a staged connectivity check with timings.",
            flush=True,
        )
        return 1

    if usage is None:
        print(f"RESULT: fetch FAILED ({type(error).__name__}: {error})", flush=True)
        if isinstance(error, FetchError):
            print("\nWhat this means:", flush=True)
            print(
                "- If no credentials were found: set MISTRAL_API_KEY or create the "
                "dotenv file.",
                flush=True,
            )
            print(
                "- If credentials were rejected: the endpoint likely needs a browser\n"
                "  session. As a fallback, copy your browser session's raw Cookie\n"
                "  header into a file and point auth.cookie_file at it in",
                flush=True,
            )
            print(f"  {default_config_path()}, then re-run this probe.", flush=True)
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
        "\nThe Bearer-key strategy works; the indicator can run with no further setup.",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
