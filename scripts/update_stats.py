#!/usr/bin/env python3
"""Generate profile telemetry SVGs for a GitHub user from public data.

Written for amkkoussay's profile README. Outputs (assets/profile/):
  stats.svg       public counters (repos, followers, stars, contributions)
  langs.svg       primary-language share across public non-fork repos, by size
  heatmap.svg     contribution calendar, last ~53 weeks (2D)
  heatmap-3d.svg  same calendar as isometric columns

Data sources: GitHub REST API (user + repos) and the public contributions
calendar page. A GITHUB_TOKEN env var is used when present (raises rate
limits); the script also works unauthenticated for public data.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from collections import defaultdict
from datetime import date, timedelta
from html import escape
from pathlib import Path

USER = os.environ.get("PROFILE_USER", "amkkoussay")
OUT = Path(__file__).resolve().parent.parent / "assets" / "profile"

# Dark royal-blue palette
BG = "#0b1220"
PANEL = "#101a2e"
TEXT = "#e6edf7"
MUTED = "#8fa3bf"
ACCENT = "#38bdf8"
LEVELS = ["#16233c", "#0e3a5c", "#0369a1", "#0ea5e9", "#bae6fd"]
FONT = "Segoe UI, Ubuntu, Helvetica, Arial, sans-serif"


def http_get(url: str) -> bytes:
    headers = {"User-Agent": "profile-telemetry", "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def fetch_user_and_repos() -> tuple[dict, list[dict]]:
    user = json.loads(http_get(f"https://api.github.com/users/{USER}"))
    repos: list[dict] = []
    page = 1
    while True:
        batch = json.loads(
            http_get(f"https://api.github.com/users/{USER}/repos?per_page=100&page={page}")
        )
        repos.extend(batch)
        if len(batch) < 100:
            return user, repos
        page += 1


def fetch_calendar() -> list[tuple[date, int, int]]:
    """Return [(day, count, level)] from the public contributions page."""
    html = http_get(f"https://github.com/users/{USER}/contributions").decode("utf-8", "replace")
    # Each day cell: data-date="YYYY-MM-DD" ... data-level="N", with a
    # tooltip "N contributions on ..." (or "No contributions on ...").
    cells = re.findall(
        r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', html
    )
    days: dict[date, tuple[int, int]] = {}
    pattern = re.compile(
        r'data-date="(?P<d>\d{4}-\d{2}-\d{2})"[^>]*data-level="(?P<l>\d)"'
        r'.*?<tool-tip[^>]*>(?P<t>[^<]*)</tool-tip>',
        re.S,
    )
    for m in pattern.finditer(html):
        day = date.fromisoformat(m.group("d"))
        tip = m.group("t")
        num = re.match(r"(\d+)", tip)
        count = int(num.group(1)) if num else 0
        days[day] = (count, int(m.group("l")))
    if not days:  # fallback: levels only, count unknown -> use level as proxy
        for d, lvl in cells:
            days[date.fromisoformat(d)] = (0, int(lvl))
    return sorted((d, c, l) for d, (c, l) in days.items())


def weeks_grid(days: list[tuple[date, int, int]]) -> list[list[tuple[date, int, int] | None]]:
    """Arrange days into week columns (rows = Sun..Sat like GitHub)."""
    if not days:
        return []
    first = days[0][0] - timedelta(days=(days[0][0].weekday() + 1) % 7)
    last = days[-1][0]
    by_day = {d: (c, l) for d, c, l in days}
    cols = []
    cur = first
    while cur <= last:
        col = []
        for r in range(7):
            d = cur + timedelta(days=r)
            col.append((d, *by_day[d]) if d in by_day else None)
        cols.append(col)
        cur += timedelta(days=7)
    return cols


def frame(width: int, height: int, title: str, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">'
        f'<rect width="{width}" height="{height}" rx="12" fill="{BG}"/>'
        f'<rect x="1" y="1" width="{width-2}" height="{height-2}" rx="12" '
        f'fill="none" stroke="#1e3a5f"/>'
        f'<text x="24" y="34" font-family="{FONT}" font-size="17" font-weight="600" '
        f'fill="{TEXT}">{escape(title)}</text>{body}</svg>\n'
    )


def build_stats(user: dict, repos: list[dict], total_contrib: int) -> str:
    stars = sum(r.get("stargazers_count", 0) for r in repos if not r.get("fork"))
    items = [
        ("Public repos", user.get("public_repos", 0)),
        ("Followers", user.get("followers", 0)),
        ("Following", user.get("following", 0)),
        ("Stars earned", stars),
        ("Contributions (last year)", total_contrib),
    ]
    w, h = 880, 150
    cell_w = (w - 48) / len(items)
    body = ""
    for i, (label, value) in enumerate(items):
        x = 24 + i * cell_w
        shown = f"{value:,}" if isinstance(value, int) else "—"
        body += (
            f'<text x="{x:.0f}" y="88" font-family="{FONT}" font-size="30" '
            f'font-weight="700" fill="{ACCENT}">{shown}</text>'
            f'<text x="{x:.0f}" y="114" font-family="{FONT}" font-size="12.5" '
            f'fill="{MUTED}">{escape(label)}</text>'
        )
    return frame(w, h, f"@{USER} — public GitHub telemetry", body)


def build_langs(repos: list[dict]) -> str:
    weight: dict[str, int] = defaultdict(int)
    for r in repos:
        if r.get("fork") or not r.get("language"):
            continue
        weight[r["language"]] += max(r.get("size", 0), 1)
    top = sorted(weight.items(), key=lambda kv: -kv[1])[:6]
    total = sum(v for _, v in top) or 1
    colors = ["#38bdf8", "#818cf8", "#34d399", "#fbbf24", "#f472b6", "#94a3b8"]
    w = 880
    h = 84 + 26 * len(top)
    body = ""
    for i, (lang, val) in enumerate(top):
        pct = 100 * val / total
        y = 62 + i * 26
        body += (
            f'<text x="24" y="{y+13}" font-family="{FONT}" font-size="13" '
            f'fill="{TEXT}">{escape(lang)}</text>'
            f'<rect x="170" y="{y}" width="560" height="14" rx="7" fill="{PANEL}"/>'
            f'<rect x="170" y="{y}" width="{560*pct/100:.0f}" height="14" rx="7" '
            f'fill="{colors[i % len(colors)]}"/>'
            f'<text x="744" y="{y+13}" font-family="{FONT}" font-size="13" '
            f'fill="{MUTED}">{pct:.1f}%</text>'
        )
    body += (
        f'<text x="24" y="{h-14}" font-family="{FONT}" font-size="11.5" fill="{MUTED}">'
        f"Primary language of public non-fork repos, weighted by repo size.</text>"
    )
    return frame(w, h, "Languages in public repositories", body)


def build_heatmap(days: list[tuple[date, int, int]]) -> str:
    cols = weeks_grid(days)
    cell, gap = 13, 3
    w = 48 + len(cols) * (cell + gap)
    h = 96 + 7 * (cell + gap)
    body = ""
    for ci, col in enumerate(cols):
        for ri, item in enumerate(col):
            if item is None:
                continue
            d, count, level = item
            x = 24 + ci * (cell + gap)
            y = 52 + ri * (cell + gap)
            body += (
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3" '
                f'fill="{LEVELS[min(level, 4)]}"><title>{count} contributions on {d}</title></rect>'
            )
    total = sum(c for _, c, _ in days)
    body += (
        f'<text x="24" y="{h-14}" font-family="{FONT}" font-size="11.5" fill="{MUTED}">'
        f"{total:,} contributions in the last year · each square is one day</text>"
    )
    return frame(w, h, "Contribution calendar", body)


def build_heatmap_3d(days: list[tuple[date, int, int]]) -> str:
    cols = weeks_grid(days)
    # Isometric projection: x axis = weeks, y axis = weekday, z = count.
    tw, th = 15.0, 7.5          # tile half-extents
    max_count = max((c for _, c, _ in days), default=1) or 1
    max_h = 64.0
    # Canvas sized to fit the projected grid.
    n_weeks, n_rows = len(cols), 7
    w = int((n_weeks + n_rows) * tw) + 48
    h = int((n_weeks + n_rows) * th + max_h) + 110
    ox = 24 + n_rows * tw
    oy = 56 + max_h
    tops = ["#16233c", "#155e8a", "#0284c7", "#38bdf8", "#e0f2fe"]
    lefts = ["#101a2e", "#0e3a5c", "#0369a1", "#0ea5e9", "#7dd3fc"]
    rights = ["#0b1424", "#0a2c46", "#075985", "#0284c7", "#38bdf8"]
    parts: list[str] = []
    # Painter's order: far corner first.
    for ci in range(n_weeks):
        for ri in range(n_rows - 1, -1, -1):
            item = cols[ci][ri]
            if item is None:
                continue
            d, count, level = item
            lvl = min(level, 4)
            z = 2 + (max_h - 2) * (count / max_count) if count else 2
            cx = ox + (ci - ri) * tw
            cy = oy + (ci + ri) * th
            # top face corners
            t = [(cx, cy - th - z), (cx + tw, cy - z), (cx, cy + th - z), (cx - tw, cy - z)]
            pts = lambda ps: " ".join(f"{x:.1f},{y:.1f}" for x, y in ps)
            left = [t[3], t[2], (t[2][0], t[2][1] + z), (t[3][0], t[3][1] + z)]
            right = [t[2], t[1], (t[1][0], t[1][1] + z), (t[2][0], t[2][1] + z)]
            parts.append(
                f'<g><title>{count} contributions on {d}</title>'
                f'<polygon points="{pts(left)}" fill="{lefts[lvl]}"/>'
                f'<polygon points="{pts(right)}" fill="{rights[lvl]}"/>'
                f'<polygon points="{pts(t)}" fill="{tops[lvl]}"/></g>'
            )
    total = sum(c for _, c, _ in days)
    body = "".join(parts) + (
        f'<text x="24" y="{h-14}" font-family="{FONT}" font-size="11.5" fill="{MUTED}">'
        f"{total:,} contributions in the last year · column height = contributions that day</text>"
    )
    return frame(w, h, "Contributions in 3D", body)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    user, repos = fetch_user_and_repos()
    days = fetch_calendar()
    if not days:
        print("No contribution calendar data fetched", file=sys.stderr)
        return 1
    total = sum(c for _, c, _ in days)
    outputs = {
        "stats.svg": build_stats(user, repos, total),
        "langs.svg": build_langs(repos),
        "heatmap.svg": build_heatmap(days),
        "heatmap-3d.svg": build_heatmap_3d(days),
    }
    for name, svg in outputs.items():
        (OUT / name).write_text(svg, encoding="utf-8")
        print(f"wrote {name} ({len(svg)} bytes)")
    print(f"user={USER} repos={len(repos)} days={len(days)} contributions={total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
