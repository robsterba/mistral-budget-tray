.PHONY: run gui-mock validate test probe diagnose install uninstall install-autostart

# Absolute path of the installed command, if pipx put it on PATH.
INSTALLED_BIN = $(shell command -v mistral-budget-tray 2>/dev/null)

run:
	python3 -m mistral_budget_tray

# GUI with synthetic data cycling through all states (no network, no key).
gui-mock:
	python3 -m mistral_budget_tray run --provider mock

validate:
	python3 -m mistral_budget_tray validate --no-network

test:
	python3 -m pytest -q

# One-shot check of which auth strategy works for the budget endpoint.
probe:
	python3 -m mistral_budget_tray probe

# Credential-free, staged connectivity check with timings (no key involved).
diagnose:
	python3 -m mistral_budget_tray diagnose

# Install as a user command via pipx. --system-site-packages exposes the
# system PyGObject (python3-gi) to the pipx venv; no PyPI build needed.
# --force makes this idempotent: rerun it to upgrade after code changes.
install:
	pipx install --system-site-packages --force .

uninstall:
	pipx uninstall mistral-budget-tray

install-autostart:
	mkdir -p ~/.config/autostart
	{ \
	  printf '%s\n' '[Desktop Entry]' \
	    'Type=Application' \
	    'Name=Mistral Budget Tray' \
	    'Comment=Mistral Pro plan budget indicator' \
	    'Categories=Utility;' \
	    'X-GNOME-Autostart-enabled=true'; \
	  if [ -n "$(INSTALLED_BIN)" ]; then \
	    printf 'Exec=%s\n' '$(INSTALLED_BIN)'; \
	  else \
	    printf '%s\n' 'Exec=python3 -m mistral_budget_tray' 'Path=$(CURDIR)'; \
	  fi; \
	} > ~/.config/autostart/mistral-budget-tray.desktop
	@if [ -n "$(INSTALLED_BIN)" ]; then \
	  echo "Autostart installed (Exec=$(INSTALLED_BIN))."; \
	else \
	  echo "Autostart installed (runs from $(CURDIR); 'make install' to use the installed command instead)."; \
	fi
