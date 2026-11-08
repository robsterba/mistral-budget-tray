"""Tray indicator wiring: Ayatana AppIndicator, menu, refresh loop."""

from __future__ import annotations

import signal
import subprocess
import threading
from datetime import datetime

import gi

gi.require_version("AyatanaAppIndicator3", "0.1")
gi.require_version("Gtk", "3.0")
gi.require_version("GLib", "2.0")
gi.require_version("GLibUnix", "2.0")

from gi.repository import AyatanaAppIndicator3 as AppIndicator
from gi.repository import GLib, GLibUnix, Gtk

from .config import Config
from .fetch import UsageProvider
from .icons import error_icon_path, icon_path
from .model import Usage
from .state import classify, format_budget, format_reset


class Indicator:
    """Owns the tray icon, the menu, and the background refresh loop."""

    def __init__(self, config: Config, provider: UsageProvider) -> None:
        self._config = config
        self._provider = provider
        self._indicator = AppIndicator.Indicator.new(
            "mistral-budget-tray",
            str(error_icon_path()),
            AppIndicator.IndicatorCategory.APPLICATION_STATUS,
        )
        self._menu = Gtk.Menu()
        self._items: dict[str, Gtk.MenuItem] = {}
        self._last_usage: Usage | None = None
        self._refresh_source = 0
        self._worker_running = False
        self._worker_lock = threading.Lock()

    def start(self) -> None:
        self._build_menu()
        self._indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        self._indicator.set_menu(self._menu)
        self._indicator.set_title("Mistral budget — starting…")
        GLibUnix.signal_add(
            GLib.PRIORITY_DEFAULT, signal.SIGINT, Gtk.main_quit
        )
        self._display_error("waiting for first refresh")
        self._start_worker()

    def run(self) -> None:
        Gtk.main()

    # --- refresh loop -----------------------------------------------------

    def _start_worker(self) -> None:
        with self._worker_lock:
            if self._worker_running:
                return
            self._worker_running = True
        thread = threading.Thread(target=self._worker, daemon=True)
        thread.start()

    def _worker(self) -> None:
        box: dict[str, object] = {}

        def run() -> None:
            try:
                box["usage"] = self._provider.fetch()
            except BaseException as exc:  # noqa: BLE001 — any failure goes to the UI
                box["error"] = exc

        # A hung fetch (stuck DNS can block past any socket timeout) must not
        # wedge the indicator's refresh loop, so it runs under a watchdog.
        timeout = self._config.fetch_timeout_secs
        fetcher = threading.Thread(target=run, daemon=True)
        fetcher.start()
        fetcher.join(timeout=timeout)
        hung = fetcher.is_alive()
        with self._worker_lock:
            self._worker_running = False
        if "usage" in box:
            GLib.idle_add(self._display_usage, box["usage"])
        elif hung:
            GLib.idle_add(
                self._display_error,
                f"fetch timed out after {timeout:g}s (network hung?)",
            )
        else:
            GLib.idle_add(self._display_error, str(box.get("error", "unknown error")))

    def _on_refresh_timer(self) -> bool:
        self._refresh_source = 0
        if not self._worker_running:
            self._start_worker()
        # The worker reschedules the next tick when it completes; if it was
        # still busy, start it ourselves on the next interval.
        else:
            self._schedule_next()
        return GLib.SOURCE_REMOVE

    def _schedule_next(self) -> None:
        if self._refresh_source:
            GLib.Source.remove(self._refresh_source)
        seconds = max(int(self._config.refresh_interval_secs), 10)
        self._refresh_source = GLib.timeout_add_seconds(
            seconds, self._on_refresh_timer
        )

    # --- UI updates -------------------------------------------------------

    def _display_usage(self, usage: Usage) -> bool:
        self._last_usage = usage
        state = classify(
            usage,
            warn_pct=self._config.warn_pct,
            critical_pct=self._config.critical_pct,
        )
        icon = icon_path(state.status, round(state.max_percentage))
        self._indicator.set_icon_full(str(icon), "Mistral budget gauge")
        now = datetime.now().astimezone()
        api_pct = usage.api.usage_percentage
        vibe_pct = usage.vibe.usage_percentage
        self._indicator.set_title(
            f"Mistral — API {api_pct:.1f}% · Vibe {vibe_pct:.1f}% · updated {now:%H:%M}"
        )
        self._items["api"].set_label(format_budget("API", usage.api))
        self._items["vibe"].set_label(format_budget("Vibe", usage.vibe))
        self._items["reset"].set_label(format_reset(usage, now))
        self._schedule_next()
        return GLib.SOURCE_REMOVE

    def _display_error(self, message: str) -> bool:
        self._indicator.set_icon_full(str(error_icon_path()), "error")
        self._indicator.set_title(f"Mistral budget — error: {message}")
        self._items["reset"].set_label(f"Error: {message}")
        self._schedule_next()
        return GLib.SOURCE_REMOVE

    # --- menu -------------------------------------------------------------

    def _build_menu(self) -> None:
        for key, placeholder in (
            ("api", "API: …"),
            ("vibe", "Vibe: …"),
            ("reset", "Resets: …"),
        ):
            item = Gtk.MenuItem(label=placeholder)
            item.set_sensitive(False)
            self._menu.append(item)
            self._items[key] = item

        self._menu.append(Gtk.SeparatorMenuItem())

        refresh = Gtk.MenuItem(label="Refresh now")
        refresh.connect("activate", lambda *_: self._start_worker())
        self._menu.append(refresh)

        console = Gtk.MenuItem(label="Open console usage page")
        console.connect("activate", lambda *_: self._open_console())
        self._menu.append(console)

        self._menu.append(Gtk.SeparatorMenuItem())

        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", Gtk.main_quit)
        self._menu.append(quit_item)

        self._menu.show_all()

    def _open_console(self) -> None:
        subprocess.Popen(
            ["xdg-open", self._config.console_url],
            start_new_session=True,
        )
