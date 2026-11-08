# Mistral Budget Tray — Plan

A small system-tray indicator for GNOME that shows how much of this month's
Mistral budgets (Pro plan: $30 API + $300 Vibe Code) has been spent, always
visible in the top panel, color-coded, with details one click away.

## Current status

- Endpoint and response shape: captured and confirmed (below).
- Connectivity: verified healthy (`make diagnose`: DNS/TCP/TLS/HTTP all
  fast; an unauthenticated GET answers 302 → login redirect, host alive).
- Auth shape: the Bearer plan key gets a 302 (not accepted by this
  endpoint). The session-cookie strategy is therefore the main path; an
  earlier fall-through bug meant the cookie strategy was never actually
  reached (a 302 on the bearer attempt aborted the whole fetch) — fixed:
  401/403 and 3xx now fall through to the next strategy, and `make probe`
  prints one line per strategy so this is visible. The user's first cookie
  paste contained the DevTools "…" display truncation (caught as a latin-1
  encode crash and now reported, with the reader also accepting a whole
  "Copy as cURL" export). Awaiting the next probe run with a full cookie.
- Milestone 1 skeleton: built in this repo; fetches run under a hard
  watchdog (`general.fetch_timeout_secs`, default 30s) so a hung call can
  never wedge the indicator or the probe.
- Remaining prerequisite: `sudo apt install gir1.2-ayatanaappindicator3-0.1`
  (the tray typelib; the Ayatana runtime library is already installed).

## Decisions locked in

| Topic | Decision |
|---|---|
| Platform | Ubuntu 26.04, GNOME Shell 50.1, Wayland (`ubuntu-appindicators` extension present) |
| Form factor | System tray icon (Ayatana AppIndicator) + tooltip + menu |
| Data shown | Spend vs monthly limit, percentage + color coding |
| Stack | Python 3.14 + PyGObject; stdlib HTTP; pytest |
| Budgets | $30/mo API usage, $300/mo Vibe Code (taken from the API response) |

## Data source

There is **no official usage API for a Pro plan**. The Admin API
(`/v1/admin/usage`, `/v1/admin/spend-limit`) is Enterprise-only. The numbers we
need exist in the Mistral console panel **"View organization usage"**.

**Captured (from DevTools, raw file `mistral-info`):** the panel calls the
tRPC endpoint `billing.budget` on the console gateway host
(`https://admin.mistral.ai/api/local-trpc/billing.budget`, with the tRPC
input parameter `{"json":null,"meta":{"values":["undefined"],"v":1}}` —
kept verbatim as the default in `mistral_budget_tray/config.py`).

It returns a single JSON envelope holding both budgets, of the shape:

```json
{"result":{"data":{"json":{
  "usage_percentage": 24.805572066666667,
  "initial_budget": 30, "currency": "USD", "reset_at": "2026-12-01T00:00:00Z",
  "api_budget":  {"usage_percentage": 24.805572066666667, "initial_budget": 30,  "currency": "USD", "reset_at": "2026-12-01T00:00:00Z"},
  "vibe_budget": {"usage_percentage": 1.5963447033333333, "initial_budget": 300, "currency": "USD", "reset_at": "2026-12-01T00:00:00Z"}
}}}}
```

Spent = `initial_budget x usage_percentage / 100`. Recorded as a clean
fixture at `data/fixtures/budget_response.json`.

**Still to confirm — auth shape:** whether the endpoint accepts
`Authorization: Bearer <plan key>` or only the browser session. Run
`make probe` (= `python3 scripts/probe_auth.py`), which reads the key from
`MISTRAL_API_KEY` or `~/.vibe/.env` itself and never prints it; it reports
which auth strategy works.

Risks and mitigations:
- Unofficial endpoint, may change or vary by session → all HTTP logic lives
  in one `fetch.py` module; endpoint URL overridable in config; error state
  (grey icon) instead of crash.
- If the endpoint rejects API keys → cookie-session auth as the documented
  fallback (paste session cookie into config; expires periodically); local
  estimation from `~/.vibe/logs/session/` as the last resort.

## Architecture

```
mistral-budget-tray/
├── mistral_budget_tray/
│   ├── __main__.py      # entry point: load config, start GTK loop
│   ├── config.py        # TOML config: thresholds, interval, key env
│   ├── model.py         # Usage dataclass + parsing/validation of the envelope
│   ├── state.py         # status classification (ok/warn/critical/over)
│   ├── fetch.py         # providers: ConsoleUsageProvider, MockUsageProvider
│   ├── indicator.py     # AppIndicator setup, icon state, tooltip, menu
│   └── icons.py         # generated per-state SVG icons (gauge + color)
├── scripts/
│   ├── probe_auth.py    # local auth-strategy probe (run by the user)
│   └── network_diag.py  # credential-free staged connectivity check
├── tests/               # pytest: parse fixtures, threshold states, config
├── data/fixtures/       # recorded response fixture (no secrets)
├── config.example.toml
├── pyproject.toml
└── Makefile             # run, test, probe, diagnose, install, install-autostart
```

- Single process, GTK3 main loop; refresh in a worker thread, results applied
  via `GLib.idle_add`; scheduled every `refresh_interval_secs` (default 300)
  plus on menu "Refresh now".
- State buckets (driven by the worse of the two budgets): `ok` <70%,
  `warn` 70–90%, `critical` 90–100%, `over` ≥100%, `error` fetch failed
  (grey icon + error text in tooltip). Thresholds configurable.
- Tooltip: `Mistral — API $7.44/$30 (24.8%) · Vibe $4.79/$300 (1.6%) · resets Dec 1 (in 17d)`.
- Menu: live summary line, Refresh now, Open console usage page, Quit.
- API key: read from `MISTRAL_API_KEY` env or `~/.vibe/.env` (dotenv parse,
  never logged, never written anywhere else).

## Dependencies

- apt: `gir1.2-ayatanaappindicator3-0.1` (typelib; verified missing on this
  machine, everything else — PyGObject 3.56.2, GTK3, GLib — is ready).
- Python: no third-party runtime dependencies (PyGObject comes from the
  system package `python3-gi`; HTTP uses stdlib `urllib`).
- Icons: small generated SVGs cached under `~/.cache/`; no binary assets.

## Packaging and autostart

- Runs straight from the checkout: `python3 -m mistral_budget_tray`
  (or `make run`/`make smoke` for the mock provider).
- pipx install supported with `--system-sites-packages` so the system
  PyGObject is used (building PyGObject from PyPI needs GI headers).
- `make install-autostart` writes
  `~/.config/autostart/mistral-budget-tray.desktop` (X-GNOME-Autostart).
- Config at `~/.config/mistral-budget-tray/config.toml` with
  `config.example.toml` as the documented template.

## Milestones

1. **Skeleton end-to-end** (done in this repo): config + `MockUsageProvider` +
   tray icon cycling through states — proves the GTK/AppIndicator stack.
2. **Real data**: `ConsoleUsageProvider` against the captured endpoint;
   parsing tests against the recorded fixture; `scripts/probe_auth.py`
   settles the auth strategy (Bearer key vs session cookie).
3. **Polish**: thresholds, reset-date handling, autostart entry, tooltip
   formatting, icon generation.
4. **Optional**: small details popover (bar for API + Vibe), desktop
   notification when crossing 90%.

## Open issues

- Auth shape for `billing.budget`: Bearer plan key vs browser session —
  settled by running `make probe`.
- If session-cookie-only: how long cookies live before refresh is needed.
