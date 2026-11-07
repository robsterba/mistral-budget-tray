"""Generated SVG tray icons: a circular gauge with the live percentage."""

from __future__ import annotations

import math
import os
from pathlib import Path

from .state import Status

_CENTER = 32.0
_RADIUS = 27.0
_TRACK = "#4b4b4b"
_BACKGROUND = "#1e1e1e"

_COLORS: dict[Status, str] = {
    Status.OK: "#2ea043",
    Status.WARN: "#d29922",
    Status.CRITICAL: "#e05d21",
    Status.OVER: "#c01c28",
    Status.ERROR: "#8b8b8b",
}


def default_cache_dir() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".cache"
    return base / "mistral-budget-tray" / "icons"


def icon_path(status: Status, percentage: int, *, cache_dir: Path | None = None) -> Path:
    """Write (or reuse) the SVG for a status and whole-number percentage."""
    directory = cache_dir or default_cache_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{status.value}-{percentage}.svg"
    if not path.is_file():
        path.write_text(
            _render_svg(
                color=_COLORS[status],
                ring_pct=max(0, min(percentage, 100)),
                label=str(percentage),
            ),
            encoding="utf-8",
        )
    return path


def error_icon_path(*, cache_dir: Path | None = None) -> Path:
    directory = cache_dir or default_cache_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "error.svg"
    if not path.is_file():
        path.write_text(
            _render_svg(color=_COLORS[Status.ERROR], ring_pct=0, label="!"),
            encoding="utf-8",
        )
    return path


def _render_svg(*, color: str, ring_pct: int, label: str) -> str:
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" '
        'viewBox="0 0 64 64">',
        f'<circle cx="{_CENTER:g}" cy="{_CENTER:g}" r="31" '
        f'fill="{_BACKGROUND}" stroke="#666666" stroke-width="1"/>',
        f'<circle cx="{_CENTER:g}" cy="{_CENTER:g}" r="{_RADIUS:g}" '
        f'fill="none" stroke="{_TRACK}" stroke-width="7"/>',
    ]
    arc = _arc_path(ring_pct)
    if ring_pct >= 100:
        parts.append(
            f'<circle cx="{_CENTER:g}" cy="{_CENTER:g}" r="{_RADIUS:g}" '
            f'fill="none" stroke="{color}" stroke-width="7"/>'
        )
    elif arc:
        parts.append(
            f'<path d="{arc}" fill="none" stroke="{color}" '
            'stroke-width="7" stroke-linecap="round"/>'
        )
    font_size = 21 if len(label) <= 2 else (15 if len(label) == 3 else 12)
    parts.append(
        f'<text x="{_CENTER:g}" y="{_CENTER + 7:g}" font-family="sans-serif" '
        f'font-size="{font_size}" font-weight="bold" fill="#ffffff" '
        f'text-anchor="middle">{label}</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def _arc_path(ring_pct: int) -> str | None:
    if ring_pct <= 0:
        return None
    if ring_pct >= 100:
        return None  # full ring is drawn with a circle element by the caller
    end = math.radians(-90.0 + 3.6 * ring_pct)
    x = _CENTER + _RADIUS * math.cos(end)
    y = _CENTER + _RADIUS * math.sin(end)
    large = 1 if ring_pct > 50 else 0
    top_y = _CENTER - _RADIUS
    return (
        f"M {_CENTER:g} {top_y:g} "
        f"A {_RADIUS:g} {_RADIUS:g} 0 {large} 1 {x:.2f} {y:.2f}"
    )
