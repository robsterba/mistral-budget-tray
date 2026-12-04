"""Command-line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import Config, ConfigError, default_config_path, load_config
from .fetch import (
    ConsoleUsageProvider,
    MockUsageProvider,
    cookie_permissions_problem,
    resolve_api_key,
)

_MISSING_TYPELIB_HINT = (
    "The Ayatana AppIndicator typelib is not installed.\n"
    "Fix with:  sudo apt install gir1.2-ayatanaappindicator3-0.1"
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mistral-budget-tray",
        description="GNOME tray indicator for Mistral Pro plan budget usage.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", type=Path, default=None, help="config file path")
    sub = parser.add_subparsers(dest="command")

    run_p = sub.add_parser(
        "run", help="run the tray indicator (default when no command is given)"
    )
    run_p.add_argument(
        "--provider",
        choices=("console", "mock"),
        default="console",
        help="data source (mock cycles through synthetic states)",
    )

    val_p = sub.add_parser(
        "validate", help="check config and credentials, optionally fetch once"
    )
    val_p.add_argument(
        "--provider",
        choices=("console", "mock"),
        default="console",
        help="data source for the live fetch check",
    )
    val_p.add_argument(
        "--no-network",
        action="store_true",
        help="skip the live fetch attempt",
    )

    sub.add_parser(
        "probe",
        help="find which auth strategy works for the budget endpoint",
    )
    sub.add_parser(
        "diagnose",
        help="credential-free, staged connectivity check with timings",
    )

    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    if args.command in (None, "run"):
        provider = _build_provider(config, args.provider)
        return _run_gui(config, provider)
    if args.command == "validate":
        provider = _build_provider(config, args.provider)
        return _validate(config, provider, live=not args.no_network)
    if args.command == "probe":
        from .diag import run_probe

        return run_probe(config)
    from .diag import run_diagnose

    return run_diagnose(config)


def _build_provider(config: Config, kind: str):
    if kind == "mock":
        return MockUsageProvider()
    return ConsoleUsageProvider(config)


def _validate(config: Config, provider, *, live: bool) -> int:
    key, origin = resolve_api_key(config)
    print(f"config path:     {default_config_path()}")
    print(f"refresh:         every {config.refresh_interval_secs:g}s")
    print(f"thresholds:      warn {config.warn_pct:g}% / critical {config.critical_pct:g}%")
    print(f"endpoint:        {config.endpoint}")
    print(f"console url:     {config.console_url}")
    if key:
        print(f"api key:         found (via {origin})")
    else:
        print(f"api key:         NOT found (env {config.key_env_var}, file {config.key_dotfile})")
    if config.cookie_file is None:
        print("cookie file:     disabled (empty auth.cookie_file in config)")
    else:
        state = "present" if config.cookie_file.is_file() else "absent"
        print(f"cookie file:     {config.cookie_file} ({state})")
        problem = cookie_permissions_problem(config.cookie_file)
        if problem:
            print(f"cookie file:     WARNING: {problem}")
    if not live:
        print("live fetch:      skipped (--no-network)")
        return 0
    print("live fetch:      attempting…")
    try:
        usage = provider.fetch()
    except Exception as exc:  # noqa: BLE001 — report any failure cleanly
        print(f"live fetch:      FAILED ({type(exc).__name__}: {exc})")
        return 1
    print(
        f"live fetch:      OK — API {usage.api.usage_percentage:.1f}% of "
        f"{usage.api.currency} {usage.api.initial_budget:g}, "
        f"Vibe {usage.vibe.usage_percentage:.1f}% of "
        f"{usage.vibe.currency} {usage.vibe.initial_budget:g}"
    )
    return 0


def _run_gui(config: Config, provider) -> int:
    try:
        from .indicator import Indicator
    except (ImportError, ValueError) as exc:
        print(f"{_MISSING_TYPELIB_HINT}\n\nDetails: {exc}", file=sys.stderr)
        return 3

    tray = Indicator(config, provider)
    tray.start()
    try:
        tray.run()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
