"""Render a whiteboard-style displacement-step timing diagram SVG from a JSON spec."""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any


def _default_color(label: str, track_type: str) -> str:
    up = label.strip().upper()
    if up.startswith("LG") or "GREEN" in up:
        return "#16a34a"
    if up.startswith("LR") or "RED" in up:
        return "#dc2626"
    if track_type == "cylinder":
        return "#0284c7"
    return "#7c3aed"


def _expand_digital_points(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Insert crisp vertical transitions when consecutive points change value across steps."""
    if not pts:
        return []
    expanded: list[tuple[float, float]] = [pts[0]]
    for x, y in pts[1:]:
        px, py = expanded[-1]
        if x != px and y != py:
            expanded.append((x, py))
        expanded.append((x, y))
    return expanded


def _validate_spec(spec: dict[str, Any]) -> None:
    if not isinstance(spec, dict):
        raise ValueError("Spec root must be a JSON object.")
    if not spec.get("title"):
        raise ValueError("Spec requires non-empty 'title'.")
    steps = spec.get("steps")
    if not isinstance(steps, int) or steps < 2:
        raise ValueError("Spec 'steps' must be an integer >= 2.")
    tracks = spec.get("tracks")
    if not isinstance(tracks, list) or not tracks:
        raise ValueError("Spec 'tracks' must be a non-empty list.")
    for idx, tr in enumerate(tracks):
        if not isinstance(tr, dict):
            raise ValueError(f"Track {idx} must be an object.")
        if not tr.get("label"):
            raise ValueError(f"Track {idx} missing 'label'.")
        ttype = tr.get("type")
        if ttype not in ("cylinder", "digital"):
            raise ValueError(f"Track '{tr['label']}' has invalid type '{ttype}'; use 'cylinder' or 'digital'.")
        pts = tr.get("points")
        if not isinstance(pts, list) or len(pts) < 2:
            raise ValueError(f"Track '{tr['label']}' must have at least 2 [step, value] points.")
        for pt in pts:
            if not isinstance(pt, list) or len(pt) != 2:
                raise ValueError(f"Track '{tr['label']}' has invalid point {pt!r}; expected [step, value].")
            sx, sy = float(pt[0]), float(pt[1])
            if sx < 0 or sx > steps:
                raise ValueError(f"Track '{tr['label']}' point step {sx} out of bounds [0, {steps}].")
            if sy not in (0.0, 1.0):
                raise ValueError(f"Track '{tr['label']}' point value {sy} must be 0 or 1.")
    for tidx, tm in enumerate(spec.get("timers") or []):
        f_s = float(tm["from_step"])
        t_s = float(tm["to_step"])
        if not (0 <= f_s < t_s <= steps):
            raise ValueError(f"Timer {tidx} range [{f_s}, {t_s}] invalid for steps=0..{steps}.")
        if not tm.get("label"):
            raise ValueError(f"Timer {tidx} missing 'label'.")


def render_svg(spec: dict[str, Any]) -> str:
    _validate_spec(spec)

    title = html.escape(str(spec["title"]))
    subtitle = html.escape(str(spec.get("subtitle", "")))
    badge = html.escape(str(spec.get("badge", "P")))
    steps = int(spec["steps"])
    start_step = float(spec.get("start_step", 0))
    cycle_repeat = spec.get("cycle_repeat")
    tracks = spec["tracks"]
    timers = spec.get("timers") or []

    left_margin = 105
    right_margin = 95 if cycle_repeat else 40
    top_margin = 95
    bottom_margin = 65 if timers else 36
    step_w = 110
    row_h = 72
    wave_h = 40

    grid_w = steps * step_w
    grid_h = len(tracks) * row_h
    width = left_margin + grid_w + right_margin
    height = top_margin + grid_h + bottom_margin

    def x_px(s: float) -> float:
        return left_margin + s * step_w

    def track_y(idx: int, val: float) -> float:
        base = top_margin + idx * row_h + 52
        return base - (val * wave_h)

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" font-family="Segoe UI, Arial, sans-serif">',
        f'  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12" '
        f'fill="#ffffff" stroke="#cbd5e1" stroke-width="2"/>',
        # Header badge + title
        f'  <circle cx="42" cy="36" r="18" fill="#eff6ff" stroke="#1d4ed8" stroke-width="2.5"/>',
        f'  <text x="42" y="42" text-anchor="middle" font-size="16" font-weight="700" fill="#1e3a8a">{badge}</text>',
        f'  <text x="72" y="34" font-size="18" font-weight="700" fill="#0f172a">{title}</text>',
    ]
    if subtitle:
        parts.append(f'  <text x="72" y="54" font-size="12" fill="#475569">{subtitle}</text>')

    # Vertical dotted step lines and step numbers
    for s in range(steps + 1):
        xp = x_px(s)
        parts.append(
            f'  <line x1="{xp:.1f}" y1="{top_margin - 8}" x2="{xp:.1f}" y2="{top_margin + grid_h}" '
            f'stroke="#cbd5e1" stroke-width="1.5" stroke-dasharray="4 4"/>'
        )
        parts.append(
            f'  <text x="{xp:.1f}" y="{top_margin - 14}" text-anchor="middle" font-size="11" fill="#64748b">t{s}</text>'
        )

    # Red START label above start_step
    sx = x_px(start_step)
    parts.append(
        f'  <text x="{sx:.1f}" y="{top_margin - 28}" text-anchor="middle" font-size="12" '
        f'font-weight="700" fill="#dc2626">START</text>'
    )
    parts.append(
        f'  <polygon points="{sx - 4:.1f},{top_margin - 24} {sx + 4:.1f},{top_margin - 24} {sx:.1f},{top_margin - 18}" fill="#dc2626"/>'
    )

    # Tracks
    for idx, tr in enumerate(tracks):
        label = html.escape(str(tr["label"]))
        ttype = tr["type"]
        color = html.escape(str(tr.get("color") or _default_color(tr["label"], ttype)))
        y0 = track_y(idx, 0.0)
        y1 = track_y(idx, 1.0)

        # Label and 0/1 baselines
        parts.append(
            f'  <text x="26" y="{y0 - wave_h / 2 + 6:.1f}" font-size="20" font-weight="700" fill="#1e293b">{label}</text>'
        )
        parts.append(
            f'  <line x1="{left_margin}" y1="{y0:.1f}" x2="{left_margin + grid_w}" y2="{y0:.1f}" '
            f'stroke="#94a3b8" stroke-width="1.5"/>'
        )
        parts.append(
            f'  <line x1="{left_margin}" y1="{y1:.1f}" x2="{left_margin + grid_w}" y2="{y1:.1f}" '
            f'stroke="#f1f5f9" stroke-width="1"/>'
        )
        parts.append(f'  <text x="{left_margin - 10}" y="{y0 + 4:.1f}" text-anchor="end" font-size="10" fill="#94a3b8">0</text>')
        parts.append(f'  <text x="{left_margin - 10}" y="{y1 + 4:.1f}" text-anchor="end" font-size="10" fill="#94a3b8">1</text>')

        raw_pts = [(float(p[0]), float(p[1])) for p in tr["points"]]
        pts = _expand_digital_points(raw_pts) if ttype == "digital" else raw_pts
        coords = " ".join(f"{x_px(px):.1f},{track_y(idx, py):.1f}" for px, py in pts)
        parts.append(
            f'  <polyline points="{coords}" fill="none" stroke="{color}" stroke-width="3" '
            f'stroke-linejoin="round" stroke-linecap="round"/>'
        )

    # Under-grid timer brackets
    bracket_y = top_margin + grid_h + 16
    for tm in timers:
        x1 = x_px(float(tm["from_step"]))
        x2 = x_px(float(tm["to_step"]))
        xm = (x1 + x2) / 2.0
        tlabel = html.escape(str(tm["label"]))
        path_d = (
            f"M {x1:.1f},{bracket_y - 4} "
            f"Q {x1:.1f},{bracket_y + 4} {x1 + 8:.1f},{bracket_y + 4} "
            f"L {xm - 6:.1f},{bracket_y + 4} "
            f"L {xm:.1f},{bracket_y + 10} "
            f"L {xm + 6:.1f},{bracket_y + 4} "
            f"L {x2 - 8:.1f},{bracket_y + 4} "
            f"Q {x2:.1f},{bracket_y + 4} {x2:.1f},{bracket_y - 4}"
        )
        parts.append(f'  <path d="{path_d}" fill="none" stroke="#0f172a" stroke-width="1.8"/>')
        parts.append(
            f'  <text x="{xm:.1f}" y="{bracket_y + 28}" text-anchor="middle" font-size="13" '
            f'font-weight="600" fill="#1e3a8a">{tlabel}</text>'
        )

    # Right-hand curly brace for cycle repeat (e.g. "3x")
    if cycle_repeat:
        bx = left_margin + grid_w + 16
        yt = track_y(0, 1.0)
        yb = track_y(len(tracks) - 1, 0.0)
        ym = (yt + yb) / 2.0
        brace_d = (
            f"M {bx},{yt:.1f} "
            f"Q {bx + 12},{yt:.1f} {bx + 12},{yt + 14:.1f} "
            f"L {bx + 12},{ym - 10:.1f} "
            f"Q {bx + 12},{ym:.1f} {bx + 22},{ym:.1f} "
            f"Q {bx + 12},{ym:.1f} {bx + 12},{ym + 10:.1f} "
            f"L {bx + 12},{yb - 14:.1f} "
            f"Q {bx + 12},{yb:.1f} {bx},{yb:.1f}"
        )
        parts.append(f'  <path d="{brace_d}" fill="none" stroke="#334155" stroke-width="2"/>')
        parts.append(
            f'  <text x="{bx + 30}" y="{ym + 6:.1f}" font-size="18" font-weight="700" '
            f'fill="#0f172a">{html.escape(str(cycle_repeat))}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Render an Omron PLC timing diagram SVG from a JSON spec.")
    parser.add_argument("--spec", required=True, help="Path to input JSON timing spec.")
    parser.add_argument("--out", required=True, help="Path to output .svg file.")
    args = parser.parse_args()

    try:
        spec_path = Path(args.spec)
        if not spec_path.exists():
            raise FileNotFoundError(f"Spec file not found: {spec_path}")
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        svg = render_svg(spec)
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(svg, encoding="utf-8")
        print(f"Rendered timing diagram SVG -> {out_path}")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
