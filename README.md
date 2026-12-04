# mistral-budget-tray

A small system-tray indicator for GNOME that shows how much of this month's
Mistral plan budgets (Pro plan: $30 API + $300 Vibe Code) has been spent —
always visible in the top panel, color-coded, with details one click away.

No third-party Python dependencies, no telemetry, and your credentials never
leave your machine.

## What you get

A tray icon shaped like a gauge, showing the higher of the two budget
percentages, refreshed every 5 minutes:

| State | Meaning | Color |
|---|---|---|
| ok | under 70% of budget | green |
| warn | 70–90% | yellow |
| critical | 90–100% | orange |
| over | 100%+ | red |
| error | fetch failed (e.g. session expired) | grey |

The menu shows live spend for both budgets, the reset date, a "Refresh now"
entry, and a link to the console usage page.

## Requirements

- Linux with GNOME Shell (or another desktop with an AppIndicator/SNI host,
  e.g. KDE Plasma, XFCE with the extension)
- Python 3.12+
- System packages (Ubuntu/Debian):

```sh
sudo apt install python3-gi gir1.2-ayatanaappindicator3-0.1
```

The tray needs the `ubuntu-appindicators` GNOME extension (present by default
on Ubuntu).

## Install

With [pipx](https://pipx.pypa.io/) — the recommended way:

```sh
git clone https://github.com/robsterba/mistral-budget-tray.git
cd mistral-budget-tray
make install          # pipx install --system-site-packages --force .
```

`--system-site-packages` lets the app use the system PyGObject (`python3-gi`),
which is why no build toolchain is needed. The `mistral-budget-tray` command is
then on your PATH; rerun `make install` after pulling changes to upgrade.

Or run straight from the checkout without installing:

```sh
python3 -m mistral_budget_tray
```

To start it with your session:

```sh
make install-autostart   # writes ~/.config/autostart/mistral-budget-tray.desktop
```

## Setup: getting your budget numbers

Mistral has **no official usage API for a Pro plan**, so the tray reads the
same endpoint the console's "View organization usage" panel uses, with the
same authentication as your browser. It tries, in order:

1. `Authorization: Bearer <key>` from `MISTRAL_API_KEY` or a dotenv file —
   accepted if Mistral ever enables this for the endpoint;
2. your browser **session cookie**, from
   `~/.config/mistral-budget-tray/cookies.txt`.

In practice the cookie is what works today, so first run:

```sh
mistral-budget-tray probe
```

then, while signed in to the console at `admin.mistral.ai`:

1. Open DevTools → Network, click any request to `admin.mistral.ai`.
2. Right-click → Copy → **Copy as cURL (bash)**.
3. Paste the whole command into
   `~/.config/mistral-budget-tray/cookies.txt` (the loader extracts the
   cookie header; a bare raw cookie value also works, single line).
4. `chmod 600 ~/.config/mistral-budget-tray/cookies.txt` — it is a login
   credential. (The app warns you if the file is readable by others.)

Do **not** copy cookie values from the DevTools "Cookies" table — long values
display truncated with "…" and won't work; the cURL copy contains the full
value.

Session cookies expire periodically. When the icon turns grey with an auth
error, re-copy a fresh cookie and use the menu's "Refresh now". Everything
else — endpoint, thresholds, refresh interval — is optional configuration.

## Configuration

Optional; defaults are fine. Copy `config.example.toml` to
`~/.config/mistral-budget-tray/config.toml` to change:

| Key | Default | Meaning |
|---|---|---|
| `general.refresh_interval_secs` | 300 | seconds between refreshes (10–86400) |
| `general.fetch_timeout_secs` | 30 | hard cap on one fetch (15–300), so a hung call can't wedge the tray |
| `general.console_url` | `https://admin.mistral.ai/subscription` | target of the "Open console usage page" menu entry |
| `general.endpoint` / `general.trpc_input` | captured values | override only if the console API changes |
| `thresholds.warn_pct` / `critical_pct` | 70 / 90 | icon color thresholds |
| `auth.key_env_var` | `MISTRAL_API_KEY` | env var for the API-key strategy |
| `auth.key_dotfile` | `~/.vibe/.env` | dotenv fallback for the key |
| `auth.cookie_file` | `~/.config/mistral-budget-tray/cookies.txt` | session cookie file; set to `""` to disable |

Check your setup any time:

```sh
mistral-budget-tray validate   # config + credentials summary, one live fetch
mistral-budget-tray probe       # reports which auth strategy works
mistral-budget-tray diagnose    # credential-free connectivity check with timings
```

## Security and privacy

- Credentials (API key, session cookie) are read from env vars or local
  files only; they are never logged, printed, or written anywhere else.
- No analytics, no accounts, no data leaves the machine except the single
  request to `admin.mistral.ai`.
- Keep `cookies.txt` at mode 600 (`chmod 600`); the tool warns when it is
  group/world readable.
- The HTTP client never follows redirects: an API endpoint redirecting means
  the credentials did not take, and following it would fetch a login page.

## How it works

```
mistral_budget_tray/
├── __main__.py   # CLI: run (default), validate, probe, diagnose
├── config.py     # TOML config: thresholds, interval, credentials locations
├── model.py      # Usage/Budget dataclasses + parsing of the tRPC envelope
├── state.py      # status classification (ok/warn/critical/over/error)
├── fetch.py      # ConsoleUsageProvider (auth strategies) + mock provider
├── diag.py       # auth probe + staged connectivity diagnostics
├── indicator.py  # AppIndicator wiring, menu, background refresh loop
└── icons.py      # generated per-state SVG gauge icons (cached in ~/.cache)
```

Single process, GTK3 main loop; refreshes run in a worker thread under a
watchdog and results are applied on the main thread. Tests (`python3 -m
pytest`) cover parsing, thresholds, config, and the auth fall-through with a
local HTTP server — no network access needed:

```sh
make test          # run the suite
make gui-mock      # see the tray cycle through all states with synthetic data
```

## Limitations

- The budget endpoint is unofficial; it may change without notice. The
  endpoint URL is configurable, and a broken fetch degrades to a grey "error"
  icon rather than crashing.
- Auth relies on a browser session cookie that expires periodically —
  renewal is the paste described in Setup. `probe` tells you exactly which
  strategy is working and why the others aren't.

## License

[MIT](LICENSE)
