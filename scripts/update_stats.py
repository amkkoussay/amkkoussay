#!/usr/bin/env python3
"""Dynamically updates stats.svg, langs.svg, heatmap.svg e heatmap-3d.svg.

Uses GITHUB_TOKEN via GraphQL (public data only)
with automatic fallback to public GitHub endpoints.
"""

from __future__ import annotations

import html
import json
import math
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

USERNAME = os.environ.get("GITHUB_REPOSITORY_OWNER", "amkkoussay")
TOKEN = os.environ.get("GITHUB_TOKEN") or ""
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT_DIR, "assets", "profile")

CARD = "#111622"
BORDER = "#232a3b"
CYAN = "#38bdf8"
AMBER = "#f59e0b"
GREEN = "#34d399"
MAGENTA = "#c084fc"
TEXT = "#f1f5f9"
MUTED = "#94a3b8"

MONO = "'JetBrains Mono','Cascadia Code',Consolas,'SF Mono',Menlo,monospace"
SANS = "'Segoe UI',Inter,Roboto,'Helvetica Neue',Arial,sans-serif"

LEVEL_COLORS = ["#171e2e", "#0e3a5c", "#0284c7", "#38bdf8", "#bae6fd"]
LEVEL_3D = [
    ("#1b2336", "#141a29", "#101521"),
    ("#145374", "#0e3b54", "#0a2c40"),
    ("#0ea5e9", "#0284c7", "#0369a1"),
    ("#38bdf8", "#0ea5e9", "#0284c7"),
    ("#e0f2fe", "#7dd3fc", "#38bdf8"),
]
MONTHS_PT = ["", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def fmt_int(n: int) -> str:
    return f"{n:,}"


def write_svg(name: str, content: str) -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, name)
    cleaned = content.strip() + "\n"
    ET.fromstring(cleaned)
    with open(path, "w", encoding="utf-8") as f:
        f.write(cleaned)
    print(f"OK: {name}")


def http_get(url: str, headers: dict[str, str] | None = None) -> str:
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "koussay-profile-bot"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8")


def fetch_graphql(username: str, token: str) -> dict | None:
    if not token:
        return None
    query = """
    query($login: String!) {
      user(login: $login) {
        publicRepos: repositories(first: 100, isFork: false, ownerAffiliations: OWNER, privacy: PUBLIC) {
          totalCount
        }
        repositories(first: 100, isFork: false, ownerAffiliations: OWNER, privacy: PUBLIC) {
          totalCount
          nodes {
            stargazerCount
            languages(first: 6, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name color }
              }
            }
          }
        }
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "koussay-profile-bot",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if "errors" in data or not data.get("data", {}).get("user"):
            return None
        return data["data"]["user"]
    except Exception as exc:
        print(f"GraphQL fallback ({exc})")
        return None


def fetch_public_data(username: str) -> tuple[int, int, list[tuple[str, float, str]], int, list[dict]]:
    user = json.loads(http_get(f"https://api.github.com/users/{username}"))
    repos = json.loads(http_get(f"https://api.github.com/users/{username}/repos?per_page=100"))

    repo_count = user.get("public_repos", 0)
    stars = sum(r.get("stargazers_count", 0) for r in repos if not r.get("fork"))

    lang_counts: dict[str, int] = {}
    for r in repos:
        if not r.get("fork") and r.get("language"):
            lang = r["language"]
            lang_counts[lang] = lang_counts.get(lang, 0) + 1
    total_l = sum(lang_counts.values()) or 1
    lang_colors = {
        "Go": "#00ADD8",
        "HTML": "#e34c26",
        "TypeScript": "#3178c6",
        "JavaScript": "#f1e05a",
        "Shell": "#89e051",
        "CSS": "#a78bfa",
        "Java": "#b07219",
        "Python": "#3572A5",
    }
    langs = [
        (k, (v / total_l) * 100.0, lang_colors.get(k, "#94a3b8"))
        for k, v in sorted(lang_counts.items(), key=lambda x: -x[1])[:6]
    ]

    cal_html = http_get(f"https://github.com/users/{username}/contributions")
    cells = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*id="([^"]+)"[^>]*data-level="(\d)"', cal_html)
    if not cells:
        cells = re.findall(r'id="([^"]+)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', cal_html)
        cells = [(d, i, l) for (i, d, l) in cells]
    tips = dict(re.findall(r'<tool-tip[^>]*for="([^"]+)"[^>]*>([^<]+)</tool-tip>', cal_html))

    days = []
    for dt, cid, lvl in cells:
        tip = tips.get(cid, "")
        m = re.match(r"(\d+)\s+contribution", tip)
        cnt = int(m.group(1)) if m else 0
        days.append({"date": dt, "level": int(lvl), "count": cnt})
    days.sort(key=lambda d: d["date"])

    m_total = re.search(r"([\d,\.]+)\s+contributions\s+in the last year", cal_html)
    total_contrib = int(m_total.group(1).replace(",", "")) if m_total else sum(d["count"] for d in days)
    return repo_count, stars, langs, total_contrib, days


def load_data() -> tuple[int, int, list[tuple[str, float, str]], int, list[dict], str]:
    gql = fetch_graphql(USERNAME, TOKEN)
    if gql:
        repos_node = gql["repositories"]
        repo_count = gql["publicRepos"]["totalCount"]
        stars = sum(n["stargazerCount"] for n in repos_node["nodes"])
        lang_bytes: dict[str, tuple[int, str]] = {}
        for n in repos_node["nodes"]:
            for edge in n["languages"]["edges"]:
                name = edge["node"]["name"]
                col = edge["node"].get("color") or "#94a3b8"
                prev_sz, _ = lang_bytes.get(name, (0, col))
                lang_bytes[name] = (prev_sz + edge["size"], col)
        total_b = sum(v[0] for v in lang_bytes.values()) or 1
        langs = [
            (k, (v[0] / total_b) * 100.0, v[1])
            for k, v in sorted(lang_bytes.items(), key=lambda x: -x[1][0])[:6]
        ]

        lvl_map = {
            "NONE": 0,
            "FIRST_QUARTILE": 1,
            "SECOND_QUARTILE": 2,
            "THIRD_QUARTILE": 3,
            "FOURTH_QUARTILE": 4,
        }
        cal = gql["contributionsCollection"]["contributionCalendar"]
        days = []
        for w in cal["weeks"]:
            for d in w["contributionDays"]:
                days.append({
                    "date": d["date"],
                    "level": lvl_map.get(d["contributionLevel"], 0),
                    "count": d["contributionCount"],
                })
        return repo_count, stars, langs, cal["totalContributions"], days, "GitHub GraphQL API"

    repo_count, stars, langs, total_contrib, days = fetch_public_data(USERNAME)
    return repo_count, stars, langs, total_contrib, days, "GitHub public API"


def compute_metrics(days: list[dict]) -> tuple[int, int, float]:
    active = sum(1 for d in days if d["count"] > 0)
    total = sum(d["count"] for d in days)
    max_streak = 0
    cur = 0
    for d in days:
        if d["count"] > 0:
            cur += 1
            max_streak = max(max_streak, cur)
        else:
            cur = 0
    avg = (total / active) if active else 0.0
    return active, max_streak, avg


def group_weeks(days: list[dict]) -> list[list[dict | None]]:
    weeks: list[list[dict | None]] = []
    cur_week: list[dict | None] = [None] * 7
    for d in days:
        dt = datetime.strptime(d["date"], "%Y-%m-%d")
        dow = (dt.weekday() + 1) % 7
        if dow == 0 and any(cur_week):
            weeks.append(cur_week)
            cur_week = [None] * 7
        cur_week[dow] = d
    if any(cur_week):
        weeks.append(cur_week)
    return weeks


def build_stats(total: int, active: int, repo_count: int, stars: int) -> str:
    cards = [
        (fmt_int(total), "LAST YEAR", "contributions", CYAN),
        (str(active), "ACTIVE DAYS", "in the last 12 months", GREEN),
        (str(repo_count), "REPOSITORIES", "public only", AMBER),
        (str(stars), "STARS", "earned on projects", MAGENTA),
    ]
    cw, gap = 208, 16
    items = []
    for i, (val, label, sub, col) in enumerate(cards):
        x = i * (cw + gap)
        items.append(f"""
  <rect x="{x}" y="0" width="{cw}" height="128" rx="8" fill="{CARD}" stroke="{BORDER}" stroke-width="1.5"/>
  <rect x="{x + 18}" y="18" width="28" height="3.5" rx="1.5" fill="{col}"/>
  <text x="{x + 18}" y="68" font-family="{SANS}" font-size="36" font-weight="800" fill="{TEXT}">{val}</text>
  <text x="{x + 18}" y="92" font-family="{MONO}" font-size="11.5" font-weight="700" fill="{col}" letter-spacing="1.2">{label}</text>
  <text x="{x + 18}" y="110" font-family="{SANS}" font-size="12" fill="{MUTED}">{sub}</text>""")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 130" width="880" height="130" role="img">
<title>Métricas de github.com/{html.escape(USERNAME)}</title>
  <defs><clipPath id="scClip"><rect width="880" height="130" rx="8"/></clipPath>
  <linearGradient id="scGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{CYAN}" stop-opacity="0"/><stop offset="1" stop-color="{CYAN}" stop-opacity=".08"/></linearGradient></defs>
  {''.join(items)}
  <g clip-path="url(#scClip)"><rect x="0" y="-50" width="880" height="50" fill="url(#scGrad)"><animateTransform attributeName="transform" type="translate" values="0 0;0 200" dur="7s" repeatCount="indefinite"/></rect></g>
</svg>"""


def build_langs(langs: list[tuple[str, float, str]], source: str) -> str:
    bar_w = 832.0
    bx = 24.0
    segs = []
    for _, pct, col in langs:
        w = bar_w * (pct / 100.0)
        segs.append(f'<rect x="{bx:.1f}" y="44" width="{w:.1f}" height="10" fill="{col}"/>')
        bx += w

    legend = []
    for idx, (name, pct, col) in enumerate(langs):
        col_i = idx % 3
        row_i = idx // 3
        lx = 24 + col_i * 280
        ly = 82 + row_i * 24
        legend.append(
            f'<circle cx="{lx + 6}" cy="{ly - 4}" r="5" fill="{col}"/>'
            f'<text x="{lx + 18}" y="{ly}" font-family="{SANS}" font-size="13.5" font-weight="600" fill="{TEXT}">{html.escape(name)}</text>'
            f'<text x="{lx + 190}" y="{ly}" font-family="{MONO}" font-size="12.5" fill="{MUTED}" text-anchor="end">{pct:.1f}%</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 124" width="880" height="124" role="img">
<title>Linguagens mais usadas</title>
<defs>
  <clipPath id="barClip"><rect x="24" y="44" width="832" height="10" rx="5"/></clipPath>
  <clipPath id="scClip"><rect width="880" height="124" rx="8"/></clipPath>
  <linearGradient id="scGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{CYAN}" stop-opacity="0"/><stop offset="1" stop-color="{CYAN}" stop-opacity=".08"/></linearGradient>
</defs>
<rect x="1" y="1" width="878" height="122" rx="8" fill="{CARD}" stroke="{BORDER}" stroke-width="1.5"/>
<text x="24" y="28" font-family="{MONO}" font-size="12" font-weight="700" fill="{CYAN}" letter-spacing="1.8">LINGUAGENS MAIS USADAS</text>
<text x="856" y="28" font-family="{MONO}" font-size="11.5" fill="{MUTED}" text-anchor="end">atualização automática · {html.escape(source)}</text>
<g clip-path="url(#barClip)">{''.join(segs)}</g>
{''.join(legend)}
<g clip-path="url(#scClip)"><rect x="0" y="-50" width="880" height="50" fill="url(#scGrad)"><animateTransform attributeName="transform" type="translate" values="0 0;0 190" dur="7s" repeatCount="indefinite"/></rect></g>
</svg>"""


def build_heatmap_2d(weeks: list[list[dict | None]], total: int) -> str:
    n_weeks = len(weeks)
    ox, oy, step, size = 72, 72, 14.5, 11.5
    month_labels = []
    last_month = None

    for wi, week in enumerate(weeks):
        x = ox + wi * step
        first_day = next((d for d in week if d is not None), None)
        if first_day:
            m = int(first_day["date"][5:7])
            if m != last_month:
                if wi < n_weeks - 1:
                    month_labels.append(
                        f'<text x="{x:.1f}" y="58" font-family="{MONO}" font-size="11" fill="{MUTED}">{MONTHS_PT[m]}</text>'
                    )
                last_month = m

    dlabels = [
        f'<text x="58" y="{oy + di * step + 9.5:.1f}" font-family="{MONO}" font-size="11" fill="{MUTED}" text-anchor="end">{lbl}</text>'
        for di, lbl in [(1, "seg"), (3, "qua"), (5, "sex")]
    ]
    leg_x = 735
    leg_svg = [f'<text x="{leg_x - 8}" y="218" font-family="{MONO}" font-size="10.5" fill="{MUTED}" text-anchor="end">menos</text>']
    for i, col in enumerate(LEVEL_COLORS):
        leg_svg.append(f'<rect x="{leg_x + i * 15}" y="208" width="11" height="11" rx="2.5" fill="{col}"/>')
    leg_svg.append(f'<text x="{leg_x + 5 * 15 + 4}" y="218" font-family="{MONO}" font-size="10.5" fill="{MUTED}">mais</text>')

    snake_path = os.path.join(OUT_DIR, "github-snake.svg")
    snake_style = ""
    if os.path.exists(snake_path):
        with open(snake_path, encoding="utf-8") as sf:
            snake_raw = sf.read()
        inner = re.sub(r'^<svg[^>]*>', '', snake_raw.strip())
        inner = re.sub(r'</svg>\s*$', '', inner)
        m_st = re.search(r'<style[^>]*>.*?</style>', inner, flags=re.S)
        if m_st:
            snake_style = m_st.group(0)
            inner = inner.replace(snake_style, "", 1)
        # Platane/snk viewBox é "-16 -32 880 192"; translate(68, 72) scale(0.898) alinha perfeitamente ao card
        grid_content = f'<g transform="translate(68, 72) scale(0.898)">{inner}</g>'
    else:
        cells_svg = []
        for wi, week in enumerate(weeks):
            x = ox + wi * step
            for di, d in enumerate(week):
                if d is None:
                    continue
                y = oy + di * step
                col = LEVEL_COLORS[min(d["level"], 4)]
                cells_svg.append(
                    f'<rect x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}" rx="2.5" fill="{col}">'
                    f'<title>{d["date"]}: {d["count"]} contributions</title></rect>'
                )
        grid_content = "".join(cells_svg)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 234" width="880" height="234" role="img">
<title>Contributions in the last year: {fmt_int(total)}</title>
{snake_style}
<defs>
  <clipPath id="scClip"><rect width="880" height="234" rx="8"/></clipPath>
  <linearGradient id="scGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{CYAN}" stop-opacity="0"/><stop offset="1" stop-color="{CYAN}" stop-opacity=".08"/></linearGradient>
</defs>
<rect x="1" y="1" width="878" height="232" rx="8" fill="{CARD}" stroke="{BORDER}" stroke-width="1.5"/>
<text x="24" y="30" font-family="{MONO}" font-size="12" font-weight="700" fill="{CYAN}" letter-spacing="1.8">CONTRIBUTIONS IN THE LAST YEAR</text>
<text x="856" y="30" font-family="{MONO}" font-size="12" fill="{TEXT}" text-anchor="end"><tspan font-weight="700">{fmt_int(total)}</tspan><tspan fill="{MUTED}"> contributions</tspan></text>
{''.join(month_labels)}
{''.join(dlabels)}
{grid_content}
{''.join(leg_svg)}
<g clip-path="url(#scClip)"><rect x="0" y="-60" width="880" height="60" fill="url(#scGrad)"><animateTransform attributeName="transform" type="translate" values="0 0;0 310" dur="7s" repeatCount="indefinite"/></rect></g>
</svg>"""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 214" width="880" height="214" role="img">
<title>Contributions in the last year: {fmt_int(total)}</title>
<defs>
  <linearGradient id="scanBar" x1="0" x2="1">
    <stop offset="0" stop-color="{CYAN}" stop-opacity="0"/>
    <stop offset=".5" stop-color="{CYAN}" stop-opacity=".16"/>
    <stop offset="1" stop-color="{CYAN}" stop-opacity="0"/>
  </linearGradient>
  <clipPath id="gridClip"><rect x="70" y="70" width="772" height="106" rx="4"/></clipPath>
</defs>
<rect x="1" y="1" width="878" height="212" rx="8" fill="{CARD}" stroke="{BORDER}" stroke-width="1.5"/>
<text x="24" y="30" font-family="{MONO}" font-size="12" font-weight="700" fill="{CYAN}" letter-spacing="1.8">CONTRIBUTIONS IN THE LAST YEAR</text>
<text x="856" y="30" font-family="{MONO}" font-size="12" fill="{TEXT}" text-anchor="end"><tspan font-weight="700">{fmt_int(total)}</tspan><tspan fill="{MUTED}"> contributions</tspan></text>
{''.join(month_labels)}
{''.join(dlabels)}
{''.join(cells_svg)}
<g clip-path="url(#gridClip)">
  <rect x="-80" y="70" width="80" height="106" fill="url(#scanBar)">
    <animate attributeName="x" values="-80;860;860" keyTimes="0;.55;1" dur="5.5s" repeatCount="indefinite"/>
  </rect>
</g>
{''.join(leg_svg)}
</svg>"""


def build_heatmap_3d(weeks: list[list[dict | None]], total: int, active: int, streak: int, avg: float) -> str:
    ox, oy = 175.0, 165.0
    wx, wy = 11.4, 3.1
    dx, dy = -12.0, 5.2

    max_cnt = max((d["count"] for w in weeks for d in w if d is not None), default=1)
    max_log = math.log1p(max_cnt)

    def iso(u: float, v: float, z: float = 0.0) -> tuple[float, float]:
        return ox + u * wx + v * dx, oy + u * wy + v * dy - z

    prisms, month_labels = [], []
    last_month = None
    for wi, week in enumerate(weeks):
        first_day = next((d for d in week if d is not None), None)
        if first_day:
            m = int(first_day["date"][5:7])
            if m != last_month:
                if wi < len(weeks) - 1:
                    mx, my = iso(wi, 7.6, 0.0)
                    month_labels.append(
                        f'<text x="{mx:.1f}" y="{my:.1f}" font-family="{MONO}" font-size="10.5" fill="{MUTED}" text-anchor="middle">{MONTHS_PT[m]}</text>'
                    )
                last_month = m

        for di, d in enumerate(week):
            if d is None:
                continue
            cnt = d["count"]
            lvl = min(d["level"], 4)
            top_c, left_c, right_c = LEVEL_3D[lvl]
            h = 2.0 if cnt == 0 else (6.0 + 62.0 * (math.log1p(cnt) / max_log))

            u0, u1 = wi + 0.12, wi + 0.86
            v0, v1 = di + 0.12, di + 0.86
            t0, t1, t2, t3 = iso(u0, v0, h), iso(u1, v0, h), iso(u1, v1, h), iso(u0, v1, h)
            b1, b2, b3 = iso(u1, v0, 0), iso(u1, v1, 0), iso(u0, v1, 0)

            top_pts = f"{t0[0]:.1f},{t0[1]:.1f} {t1[0]:.1f},{t1[1]:.1f} {t2[0]:.1f},{t2[1]:.1f} {t3[0]:.1f},{t3[1]:.1f}"
            if cnt > 0:
                left_pts = f"{t3[0]:.1f},{t3[1]:.1f} {t2[0]:.1f},{t2[1]:.1f} {b2[0]:.1f},{b2[1]:.1f} {b3[0]:.1f},{b3[1]:.1f}"
                right_pts = f"{t2[0]:.1f},{t2[1]:.1f} {t1[0]:.1f},{t1[1]:.1f} {b1[0]:.1f},{b1[1]:.1f} {b2[0]:.1f},{b2[1]:.1f}"
                prisms.append(
                    f'<g><title>{d["date"]}: {cnt} contributions</title>'
                    f'<polygon points="{left_pts}" fill="{left_c}"/>'
                    f'<polygon points="{right_pts}" fill="{right_c}"/>'
                    f'<polygon points="{top_pts}" fill="{top_c}"/></g>'
                )
            else:
                prisms.append(f'<polygon points="{top_pts}" fill="{top_c}"/>')

    dlabels = []
    for di, lbl in [(1, "seg"), (3, "qua"), (5, "sex")]:
        lx, ly = iso(-1.4, di + 0.5, 0.0)
        dlabels.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" font-family="{MONO}" font-size="10.5" fill="{MUTED}" text-anchor="end">{lbl}</text>'
        )

    avg_str = f"{avg:.1f}".replace(".", ",")
    leg_x = 760
    leg_3d = [
        f'<text x="{leg_x - 8}" y="78" font-family="{MONO}" font-size="10.5" fill="{MUTED}" text-anchor="end">menos</text>',
        f'<text x="856" y="78" font-family="{MONO}" font-size="10.5" fill="{MUTED}" text-anchor="end">mais</text>',
        f'<text x="856" y="96" font-family="{MONO}" font-size="10" fill="{MUTED}" text-anchor="end">height = contributions that day</text>',
    ]
    for i, col in enumerate(LEVEL_COLORS):
        bh = 5 + i * 3
        leg_3d.append(f'<rect x="{leg_x + i * 13}" y="{80 - bh}" width="9" height="{bh}" rx="1.5" fill="{col}"/>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 390" width="880" height="390" role="img">
<title>Contribuições no último ano em 3D: {fmt_int(total)}</title>
<defs>
  <clipPath id="scClip"><rect width="880" height="390" rx="8"/></clipPath>
  <linearGradient id="scGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{CYAN}" stop-opacity="0"/><stop offset="1" stop-color="{CYAN}" stop-opacity=".08"/></linearGradient>
</defs>
<rect x="1" y="1" width="878" height="388" rx="8" fill="{CARD}" stroke="{BORDER}" stroke-width="1.5"/>
<text x="24" y="30" font-family="{MONO}" font-size="12" font-weight="700" fill="{CYAN}" letter-spacing="1.8">CONTRIBUTIONS IN THE LAST YEAR · 3D</text>
<text x="856" y="30" font-family="{MONO}" font-size="12" fill="{TEXT}" text-anchor="end"><tspan font-weight="700">{fmt_int(total)}</tspan><tspan fill="{MUTED}"> contributions</tspan></text>

<rect x="24" y="50" width="22" height="3" rx="1.5" fill="{CYAN}"/>
<text x="24" y="78" font-family="{SANS}" font-size="22" font-weight="800" fill="{TEXT}">{active}</text>
<text x="24" y="96" font-family="{SANS}" font-size="11.5" fill="{MUTED}">active days</text>

<rect x="150" y="50" width="22" height="3" rx="1.5" fill="{GREEN}"/>
<text x="150" y="78" font-family="{SANS}" font-size="22" font-weight="800" fill="{TEXT}">{streak} days</text>
<text x="150" y="96" font-family="{SANS}" font-size="11.5" fill="{MUTED}">maior sequência</text>

<rect x="292" y="50" width="22" height="3" rx="1.5" fill="{AMBER}"/>
<text x="292" y="78" font-family="{SANS}" font-size="22" font-weight="800" fill="{TEXT}">{avg_str}</text>
<text x="292" y="96" font-family="{SANS}" font-size="11.5" fill="{MUTED}">média por dia ativo</text>

{''.join(leg_3d)}
{''.join(dlabels)}
{''.join(month_labels)}
{''.join(prisms)}
<g clip-path="url(#scClip)"><rect x="0" y="-70" width="880" height="70" fill="url(#scGrad)"><animateTransform attributeName="transform" type="translate" values="0 0;0 480" dur="7s" repeatCount="indefinite"/></rect></g>
</svg>"""


def main() -> None:
    repo_count, stars, langs, total_contrib, days, source = load_data()
    active, streak, avg = compute_metrics(days)
    weeks = group_weeks(days)

    write_svg("stats.svg", build_stats(total_contrib, active, repo_count, stars))
    write_svg("langs.svg", build_langs(langs, source))
    write_svg("heatmap.svg", build_heatmap_2d(weeks, total_contrib))
    write_svg("heatmap-3d.svg", build_heatmap_3d(weeks, total_contrib, active, streak, avg))
    print(f"Done ({source}): total={total_contrib}, active={active}, streak={streak}, avg={avg:.1f}")


if __name__ == "__main__":
    main()
