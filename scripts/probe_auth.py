"""Local probe: find which auth strategy works for the budget endpoint.

Run from the repo root:

    python3 scripts/probe_auth.py        (or: make probe)

Prints outcomes only. The API key is read from the configured env var or the
dotenv key file and is never displayed or logged.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mistral_budget_tray.config import default_config_path, load_config  # noqa: E402
from mistral_budget_tray.fetch import (  # noqa: E402
    ConsoleUsageProvider,
    FetchError,
    resolve_api_key,
)


def main() -> int:
    config = load_config()
    key, origin = resolve_api_key(config)
    if key:
        print(f"[1/2] API key: found (via {origin})")
    else:
        print(
            f"[1/2] API key: NOT found "
            f"(looked in env {config.key_env_var} and file {config.key_dotfile})"
        )
    if config.cookie_file is not None:
        print(f"[2/2] cookie file: configured at {config.cookie_file}")
    else:
        print("[2/2] cookie file: not configured")

    print(f"\nProbing {config.endpoint} …")
    try:
        usage = ConsoleUsageProvider(config).fetch()
    except FetchError as exc:
        print(f"RESULT: fetch FAILED ({type(exc).__name__}: {exc})")
        print("\nWhat this means:")
        print("- If no credentials were found: set MISTRAL_API_KEY or create the dotenv file.")
        print("- If credentials were rejected: the endpoint likely needs a browser")
        print("  session. As a fallback, copy your browser session's raw Cookie")
        print(f"  header into a file and point auth.cookie_file at it in")
        print(f"  {default_config_path()}, then re-run this probe.")
        return 1

    print("RESULT: fetch OK")
    print(f"  API:  {usage.api.usage_percentage:.1f}% of {usage.api.currency} {usage.api.initial_budget:g}")
    print(f"  Vibe: {usage.vibe.usage_percentage:.1f}% of {usage.vibe.currency} {usage.vibe.initial_budget:g}")
    if usage.api.reset_at is not None:
        print(f"  resets: {usage.api.reset_at:%Y-%m-%d}")
    print("\nThe Bearer-key strategy works; the indicator can run with no further setup.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
