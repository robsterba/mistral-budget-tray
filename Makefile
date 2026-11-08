.PHONY: run gui-mock validate test probe diagnose install-autostart

run:
	python3 -m mistral_budget_tray

# GUI with synthetic data cycling through all states (no network, no key).
gui-mock:
	python3 -m mistral_budget_tray --provider mock

validate:
	python3 -m mistral_budget_tray --validate --no-network

test:
	python3 -m pytest -q

# One-shot check of which auth strategy works for the budget endpoint.
probe:
	python3 scripts/probe_auth.py

# Credential-free, staged connectivity check with timings (no key involved).
diagnose:
	python3 scripts/network_diag.py

install-autostart:
	mkdir -p ~/.config/autostart
	printf '%s\n' \
		'[Desktop Entry]' \
		'Type=Application' \
		'Name=Mistral Budget Tray' \
		'Comment=Mistral Pro plan budget indicator' \
		'Exec=python3 -m mistral_budget_tray' \
		'Path=$(CURDIR)' \
		'Categories=Utility;' \
		'X-GNOME-Autostart-enabled=true' \
		> ~/.config/autostart/mistral-budget-tray.desktop
	@echo "Installed ~/.config/autostart/mistral-budget-tray.desktop (Path=$(CURDIR))"
