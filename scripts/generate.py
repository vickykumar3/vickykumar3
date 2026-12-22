#!/usr/bin/env python3
"""
GitHub Profile Alive — Standalone Generator (Python 3.9+ standard library only)

Generates dark animated SVGs for your GitHub profile README:
  - assets/hero.svg       (terminal typing, shimmering name, orbiting dots)
  - assets/about.svg      (rotating headline card)
  - assets/link-*.svg     (clickable link buttons)
  - assets/project-*.svg  (project cards with animated top light streak)
  - assets/tools.svg      (tech stack pill badges)
  - assets/city.svg       (3D isometric contribution city + stats + languages donut)
  - assets/fish-tank.svg  (fish that eats only empty days, commits stay)
  - README.md             (auto-wired clickable layout)
  - preview/index.html    (local preview before pushing)

Usage:
  python3 scripts/generate.py
"""

from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import random
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "profile.json"
ASSETS_DIR = ROOT / "assets"
PREVIEW_DIR = ROOT / "preview"

GRAPHQL_URL = "https://api.github.com/graphql"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    login
    contributionsCollection {
      totalCommitContributions
      restrictedContributionsCount
      totalPullRequestContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            weekday
          }
        }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      totalCount
      nodes {
        stargazerCount
        forkCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""


def esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    c = hex_color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def mix_color(c1: str, c2: str, t: float) -> str:
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def darken(hex_color: str, factor: float) -> str:
    r, g, b = hex_to_rgb(hex_color)
    return f"#{int(r * factor):02x}{int(g * factor):02x}{int(b * factor):02x}"


def lighten(hex_color: str, factor: float) -> str:
    return mix_color(hex_color, "#ffffff", factor)


def gradient_stop(t: float) -> str:
    """Rich neon spectrum across the 12-month city skyline."""
    stops = [
        (0.00, "#4ade80"),  # emerald green
        (0.22, "#c7f464"),  # lime yellow
        (0.42, "#fb923c"),  # warm orange
        (0.62, "#f472b6"),  # pink
        (0.80, "#a855f7"),  # purple
        (1.00, "#38bdf8"),  # sky cyan
    ]
    t = max(0.0, min(1.0, t))
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t <= t1:
            local = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            return mix_color(c0, c1, local)
    return stops[-1][1]


def wrap_text(text: str, max_chars: int = 44, max_lines: int = 2) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        candidate = w if not cur else f"{cur} {w}"
        if len(candidate) <= max_chars:
            cur = candidate
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(lines) == max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and len(" ".join(words)) > len(" ".join(lines)):
        if len(lines[-1]) > max_chars - 3:
            lines[-1] = lines[-1][: max_chars - 3].rstrip()
        lines[-1] += "..."
    return lines


def compute_best_streak(days: list[dict[str, Any]]) -> int:
    best = 0
    cur = 0
    for d in days:
        if d["count"] > 0:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


def fetch_github_stats(username: str, token: str) -> dict[str, Any]:
    payload = json.dumps(
        {"query": GRAPHQL_QUERY, "variables": {"login": username}}
    ).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "github-profile-alive",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if data.get("errors"):
        raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")

    user = (data.get("data") or {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user '{username}' not found.")

    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]

    weeks: list[list[dict[str, Any]]] = []
    flat_days: list[dict[str, Any]] = []
    for w in cal["weeks"]:
        week_days = []
        for d in w["contributionDays"]:
            entry = {
                "date": d["date"],
                "count": int(d["contributionCount"]),
                "weekday": int(d["weekday"]),
            }
            week_days.append(entry)
            flat_days.append(entry)
        weeks.append(week_days)

    repos = user["repositories"]
    stars = sum(int(n["stargazerCount"]) for n in repos["nodes"])
    forks = sum(int(n["forkCount"]) for n in repos["nodes"])
    lang_sizes: dict[str, int] = defaultdict(int)
    lang_colors: dict[str, str] = {}
    for n in repos["nodes"]:
        for edge in n["languages"]["edges"]:
            lname = edge["node"]["name"]
            lcolor = edge["node"]["color"] or "#94a3b8"
            lang_sizes[lname] += int(edge["size"])
            lang_colors[lname] = lcolor

    total_bytes = sum(lang_sizes.values()) or 1
    sorted_langs = sorted(lang_sizes.items(), key=lambda x: x[1], reverse=True)
    top_langs = []
    for name, size in sorted_langs[:5]:
        top_langs.append(
            {
                "name": name,
                "pct": round(size * 100.0 / total_bytes, 1),
                "color": lang_colors[name],
            }
        )
    other_bytes = sum(size for _, size in sorted_langs[5:])
    if other_bytes > 0:
        top_langs.append(
            {
                "name": "Other",
                "pct": round(other_bytes * 100.0 / total_bytes, 1),
                "color": "#64748b",
            }
        )

    active_days = sum(1 for d in flat_days if d["count"] > 0)
    empty_days = len(flat_days) - active_days
    best_day = max(flat_days, key=lambda d: d["count"], default={"date": "", "count": 0})
    commits = int(cc["totalCommitContributions"]) + int(
        cc["restrictedContributionsCount"]
    )

    return {
        "source": "github",
        "total_contributions": int(cal["totalContributions"]),
        "commits": commits,
        "prs": int(cc["totalPullRequestContributions"]),
        "stars": stars,
        "forks": forks,
        "public_repos": int(repos["totalCount"]),
        "best_streak": compute_best_streak(flat_days),
        "active_days": active_days,
        "empty_days": empty_days,
        "best_day": best_day,
        "weeks": weeks,
        "total_languages": len(sorted_langs),
        "top_languages": top_langs,
        "updated": dt.date.today().strftime("%d %b %Y"),
    }


def make_demo_stats(seed: int = 42) -> dict[str, Any]:
    """Fallback realistic demo data for local preview when GITHUB_TOKEN is not set."""
    rng = random.Random(seed)
    today = dt.date.today()
    # Align start to Sunday 52 weeks ago
    days_since_sun = (today.weekday() + 1) % 7
    end_sunday = today - dt.timedelta(days=days_since_sun)
    start_date = end_sunday - dt.timedelta(weeks=52)

    weeks: list[list[dict[str, Any]]] = []
    flat_days: list[dict[str, Any]] = []
    cur = start_date
    for w in range(53):
        week_days = []
        for wd in range(7):
            if cur > today:
                break
            wave = 0.35 + 0.35 * math.sin(w * 0.28)
            roll = rng.random()
            if roll < wave:
                count = rng.choice([1, 2, 3, 4, 5, 7, 9, 12, 16])
                if rng.random() < 0.06:
                    count = rng.randint(20, 42)
            else:
                count = 0
            entry = {
                "date": cur.isoformat(),
                "count": count,
                "weekday": wd,
            }
            week_days.append(entry)
            flat_days.append(entry)
            cur += dt.timedelta(days=1)
        if week_days:
            weeks.append(week_days)

    total = sum(d["count"] for d in flat_days)
    active_days = sum(1 for d in flat_days if d["count"] > 0)
    empty_days = len(flat_days) - active_days
    best_day = max(flat_days, key=lambda d: d["count"], default={"date": "", "count": 0})

    return {
        "source": "demo",
        "total_contributions": total,
        "commits": int(total * 0.62),
        "prs": max(12, int(total * 0.08)),
        "stars": 24,
        "forks": 6,
        "public_repos": 18,
        "best_streak": compute_best_streak(flat_days),
        "active_days": active_days,
        "empty_days": empty_days,
        "best_day": best_day,
        "weeks": weeks,
        "total_languages": 7,
        "top_languages": [
            {"name": "Python", "pct": 46.2, "color": "#3572A5"},
            {"name": "JavaScript", "pct": 21.4, "color": "#f1e05a"},
            {"name": "TypeScript", "pct": 14.8, "color": "#3178c6"},
            {"name": "HTML", "pct": 8.9, "color": "#e34c26"},
            {"name": "CSS", "pct": 5.3, "color": "#a855f7"},
            {"name": "Other", "pct": 3.4, "color": "#64748b"},
        ],
        "updated": today.strftime("%d %b %Y"),
    }


def render_hero(cfg: dict[str, Any]) -> str:
    w, h = 840, 264
    accent = cfg["accent"]
    accent2 = cfg["accent_secondary"]
    name = esc(cfg["name"])
    handle = esc(cfg["username"])
    status = esc(cfg["status"])

    parts = [p.strip() for p in cfg["tagline"].split("/")]
    tagline_tspans = []
    for i, part in enumerate(parts):
        if i > 0:
            tagline_tspans.append(
                f'<tspan fill="{accent}" font-weight="700"> / </tspan>'
            )
        tagline_tspans.append(f'<tspan fill="#e2e8f0">{esc(part)}</tspan>')
    tagline_markup = "".join(tagline_tspans)

    badge_w = max(120, len(cfg["username"]) * 8 + 38)
    status_x = 46 + badge_w + 14
    status_w = max(140, len(cfg["status"]) * 7.8 + 40)

    # Subtle dot pattern
    dots_svg = []
    for gx in range(28, w, 40):
        for gy in range(24, h, 40):
            dots_svg.append(
                f'<circle cx="{gx}" cy="{gy}" r="1" fill="#ffffff" fill-opacity="0.06"/>'
            )

    cx, cy = 690, 132
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{name}">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="55%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#070b14"/>
    </linearGradient>
    <radialGradient id="glow1" cx="76%" cy="38%" r="48%">
      <stop offset="0%" stop-color="{accent2}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="{accent2}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glow2" cx="44%" cy="108%" r="42%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="shimmer" x1="0%" y1="0%" x2="200%" y2="0%">
      <stop offset="0%" stop-color="#e2e8f0"/>
      <stop offset="42%" stop-color="#f8fafc"/>
      <stop offset="50%" stop-color="{accent}"/>
      <stop offset="58%" stop-color="#f8fafc"/>
      <stop offset="100%" stop-color="#e2e8f0"/>
      <animate attributeName="x1" values="-100%;100%" dur="5.2s" repeatCount="indefinite"/>
      <animate attributeName="x2" values="100%;300%" dur="5.2s" repeatCount="indefinite"/>
    </linearGradient>
    <clipPath id="cardClip">
      <rect width="{w}" height="{h}" rx="18"/>
    </clipPath>
    <clipPath id="typeClip">
      <rect x="46" y="34" height="32" width="0">
        <animate attributeName="width" values="0;160;160;0" keyTimes="0;0.3;0.88;1" dur="6s" repeatCount="indefinite"/>
      </rect>
    </clipPath>
  </defs>
  <style>
    .sans {{ font-family: ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
    @keyframes blink {{ 0%, 49% {{ opacity: 1; }} 50%, 100% {{ opacity: 0; }} }}
    @keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.35; }} }}
    .cursor {{ animation: blink 1s steps(1) infinite; }}
    .pulse {{ animation: pulse 2.2s ease-in-out infinite; }}
  </style>

  <g clip-path="url(#cardClip)">
    <rect width="{w}" height="{h}" fill="url(#bg)"/>
    <rect width="{w}" height="{h}" fill="url(#glow1)"/>
    <rect width="{w}" height="{h}" fill="url(#glow2)"/>
    {''.join(dots_svg)}

    <!-- Orbit graphic -->
    <g transform="translate({cx},{cy})">
      <circle r="108" fill="none" stroke="{accent2}" stroke-opacity="0.16" stroke-width="1"/>
      <circle r="76" fill="none" stroke="{accent}" stroke-opacity="0.22" stroke-width="1" stroke-dasharray="5 6"/>
      <circle r="44" fill="none" stroke="#94a3b8" stroke-opacity="0.22" stroke-width="1"/>

      <g>
        <animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="14s" repeatCount="indefinite"/>
        <circle cx="108" cy="0" r="4" fill="{accent2}"/>
        <circle cx="-108" cy="0" r="2.5" fill="#f472b6" fill-opacity="0.85"/>
      </g>
      <g>
        <animateTransform attributeName="transform" type="rotate" from="360" to="0" dur="10s" repeatCount="indefinite"/>
        <circle cx="0" cy="-76" r="4.5" fill="{accent}"/>
        <circle cx="53" cy="54" r="2.5" fill="#38bdf8" fill-opacity="0.8"/>
      </g>
      <g>
        <animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="7s" repeatCount="indefinite"/>
        <circle cx="-44" cy="0" r="3" fill="#fb923c"/>
      </g>

      <circle r="24" fill="{accent}"/>
      <text class="mono" x="0" y="5" text-anchor="middle" font-size="13" font-weight="800" fill="#0b1120">&lt;/&gt;</text>
    </g>

    <!-- Terminal prompt -->
    <g clip-path="url(#typeClip)">
      <text class="mono" x="46" y="56" font-size="16" font-weight="600">
        <tspan fill="#94a3b8">~ $ </tspan><tspan fill="#e2e8f0">whoami</tspan>
      </text>
    </g>
    <rect class="cursor" x="148" y="41" width="9" height="19" rx="1.5" fill="{accent}" fill-opacity="0.85"/>

    <!-- Shimmering Name -->
    <text class="sans" x="46" y="128" font-size="54" font-weight="800" letter-spacing="-1.5" fill="url(#shimmer)">{name}</text>

    <!-- Tagline -->
    <text class="sans" x="46" y="168" font-size="18.5" font-weight="500">{tagline_markup}</text>

    <!-- Pills -->
    <rect x="46" y="198" width="{badge_w}" height="32" rx="16" fill="{accent}"/>
    <text class="mono" x="{46 + badge_w / 2:.1f}" y="219" text-anchor="middle" font-size="13" font-weight="700" fill="#0b1120">@{handle}</text>

    <rect x="{status_x}" y="198" width="{status_w}" height="32" rx="16" fill="#0f172a" fill-opacity="0.72" stroke="#334155" stroke-width="1"/>
    <circle class="pulse" cx="{status_x + 17}" cy="214" r="4.5" fill="#4ade80"/>
    <text class="sans" x="{status_x + 30}" y="219" font-size="13" font-weight="600" fill="#cbd5e1">{status}</text>
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="17.5" fill="none" stroke="#ffffff" stroke-opacity="0.1" stroke-width="1.5"/>
</svg>
"""


def render_about(cfg: dict[str, Any]) -> str:
    w, h = 840, 114
    accent = cfg["accent"]
    lines = cfg.get("about_lines") or [cfg["tagline"]]
    n = len(lines)
    slot = 4.0
    total_dur = slot * n

    texts = []
    for i, line in enumerate(lines):
        begin = i * slot
        fade_in_end = round((0.4 / total_dur), 3)
        hold_end = round(((slot - 0.5) / total_dur), 3)
        fade_out_end = round((slot / total_dur), 3)
        if i == 0:
            kt = f"0;{fade_in_end};{hold_end};{fade_out_end};1"
            vals = "0;1;1;0;0"
            ty = "10;0;0;-8;-8"
        else:
            start_t = round(begin / total_dur, 3)
            in_t = round((begin + 0.4) / total_dur, 3)
            h_t = round((begin + slot - 0.5) / total_dur, 3)
            out_t = round(min(1.0, (begin + slot) / total_dur), 3)
            if out_t >= 1.0:
                kt = f"0;{start_t};{in_t};{h_t};1"
                vals = "0;0;1;1;0"
                ty = "10;10;0;0;-8"
            else:
                kt = f"0;{start_t};{in_t};{h_t};{out_t};1"
                vals = "0;0;1;1;0;0"
                ty = "10;10;0;0;-8;-8"
        texts.append(
            f"""<g opacity="0">
      <animate attributeName="opacity" values="{vals}" keyTimes="{kt}" dur="{total_dur:.1f}s" repeatCount="indefinite"/>
      <animateTransform attributeName="transform" type="translate" values="{';'.join(f'0 {v}' for v in ty.split(';'))}" keyTimes="{kt}" dur="{total_dur:.1f}s" repeatCount="indefinite"/>
      <text class="sans" x="34" y="75" font-size="22" font-weight="600" fill="#f1f5f9">{esc(line)}</text>
    </g>"""
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="About">
  <defs>
    <linearGradient id="abg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="100%" stop-color="#111827"/>
    </linearGradient>
    <linearGradient id="topGlow" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{accent}" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
      <animate attributeName="x1" values="-100%;100%" dur="4.5s" repeatCount="indefinite"/>
      <animate attributeName="x2" values="0%;200%" dur="4.5s" repeatCount="indefinite"/>
    </linearGradient>
  </defs>
  <style>
    .sans {{ font-family: ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
  </style>
  <rect width="{w}" height="{h}" rx="16" fill="url(#abg)" stroke="#ffffff" stroke-opacity="0.09" stroke-width="1.2"/>
  <rect x="16" y="0" width="{w - 32}" height="2.2" fill="url(#topGlow)"/>
  <text class="mono" x="34" y="34" font-size="13" font-weight="600" fill="{accent}">~/about</text>
  <text class="mono" x="{w - 34}" y="34" text-anchor="end" font-size="12" fill="#64748b">rotating notes</text>
  {''.join(texts)}
</svg>
"""


def render_link_button(link: dict[str, Any], accent: str) -> str:
    w, h = 204, 62
    color = link.get("color", accent)
    icon = esc(link.get("icon", "↗"))
    label = esc(link.get("label", "Link"))
    val = esc(link.get("value", ""))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{label}">
  <defs>
    <linearGradient id="lbg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#090d16"/>
    </linearGradient>
    <radialGradient id="lglow" cx="15%" cy="50%" r="55%">
      <stop offset="0%" stop-color="{color}" stop-opacity="0.18"/>
      <stop offset="100%" stop-color="{color}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <style>
    .sans {{ font-family: ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
  </style>
  <rect width="{w}" height="{h}" rx="12" fill="url(#lbg)"/>
  <rect width="{w}" height="{h}" rx="12" fill="url(#lglow)"/>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="11.5" fill="none" stroke="#ffffff" stroke-opacity="0.12" stroke-width="1.2"/>
  <rect x="12" y="13" width="36" height="36" rx="10" fill="{color}" fill-opacity="0.18" stroke="{color}" stroke-opacity="0.4" stroke-width="1"/>
  <text class="sans" x="30" y="36" text-anchor="middle" font-size="14" font-weight="800" fill="{color}">{icon}</text>
  <text class="sans" x="58" y="26" font-size="11" font-weight="600" fill="#94a3b8">{label}</text>
  <text class="sans" x="58" y="45" font-size="13.5" font-weight="700" fill="#f8fafc">{val}</text>
  <text class="mono" x="{w - 14}" y="36" text-anchor="end" font-size="12" font-weight="700" fill="{accent}">-&gt;</text>
</svg>
"""


def render_project_card(proj: dict[str, Any], accent: str, idx: int) -> str:
    w, h = 412, 138
    name = esc(proj["name"])
    lang = esc(proj.get("language", "Code"))
    lcolor = proj.get("language_color", accent)
    desc_lines = wrap_text(proj.get("description", ""), max_chars=46, max_lines=2)
    desc_svg = "".join(
        f'<text class="sans" x="22" y="{66 + i * 20}" font-size="13.5" fill="#cbd5e1">{esc(line)}</text>'
        for i, line in enumerate(desc_lines)
    )
    delay = round(idx * 0.9, 2)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{name}">
  <defs>
    <linearGradient id="pbg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#0b1120"/>
    </linearGradient>
    <linearGradient id="sweep{idx}" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{accent}" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
      <animate attributeName="x1" values="-60%;120%" begin="{delay}s" dur="3.8s" repeatCount="indefinite"/>
      <animate attributeName="x2" values="0%;180%" begin="{delay}s" dur="3.8s" repeatCount="indefinite"/>
    </linearGradient>
    <clipPath id="pc{idx}">
      <rect width="{w}" height="{h}" rx="14"/>
    </clipPath>
  </defs>
  <style>
    .sans {{ font-family: ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
  </style>
  <g clip-path="url(#pc{idx})">
    <rect width="{w}" height="{h}" fill="url(#pbg)"/>
    <circle cx="{w - 28}" cy="10" r="68" fill="{lcolor}" fill-opacity="0.1"/>
    <rect x="0" y="0" width="{w}" height="2.6" fill="url(#sweep{idx})"/>
    <text class="sans" x="22" y="38" font-size="19" font-weight="800" fill="#f8fafc">{name}</text>
    {desc_svg}
    <circle cx="28" cy="112" r="5" fill="{lcolor}"/>
    <text class="sans" x="40" y="116" font-size="12.5" font-weight="600" fill="#cbd5e1">{lang}</text>
    <text class="mono" x="{w - 22}" y="116" text-anchor="end" font-size="12.5" font-weight="700" fill="{accent}">open repo -&gt;</text>
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="13.5" fill="none" stroke="#ffffff" stroke-opacity="0.1" stroke-width="1.2"/>
</svg>
"""


def render_tools(cfg: dict[str, Any]) -> str:
    w = 840
    accent = cfg["accent"]
    tools = cfg.get("tools", [])
    x = 28
    y = 54
    row_h = 34
    gap = 10
    pills = []
    for t in tools:
        pw = max(62, int(len(t) * 8.1) + 26)
        if x + pw > w - 28:
            x = 28
            y += row_h + 10
        pills.append(
            f'<rect x="{x}" y="{y}" width="{pw}" height="{row_h}" rx="9" fill="#1e293b" fill-opacity="0.72" stroke="#ffffff" stroke-opacity="0.1" stroke-width="1"/>'
        )
        pills.append(
            f'<text class="mono" x="{x + pw / 2:.1f}" y="{y + 21.5}" text-anchor="middle" font-size="12.5" font-weight="600" fill="#e2e8f0">{esc(t)}</text>'
        )
        x += pw + gap
    h = y + row_h + 24

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Tools and stack">
  <defs>
    <linearGradient id="tbg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="100%" stop-color="#0f172a"/>
    </linearGradient>
  </defs>
  <style>
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
  </style>
  <rect width="{w}" height="{h}" rx="16" fill="url(#tbg)" stroke="#ffffff" stroke-opacity="0.09" stroke-width="1.2"/>
  <text class="mono" x="28" y="34" font-size="13" font-weight="600" fill="{accent}">~/tools-and-stack</text>
  <text class="mono" x="{w - 28}" y="34" text-anchor="end" font-size="12" fill="#64748b">{len(tools)} technologies</text>
  {''.join(pills)}
</svg>
"""


def render_city(cfg: dict[str, Any], stats: dict[str, Any]) -> str:
    w, h = 880, 492
    accent = cfg["accent"]
    height_scale = float(cfg.get("city_height", 1.0))

    weeks = stats["weeks"]
    n_weeks = len(weeks)
    max_count = max(
        (d["count"] for wk in weeks for d in wk),
        default=1,
    ) or 1

    # Isometric projection parameters (col goes down-right, row goes up-right)
    dx_c, dy_c = 7.75, 4.1
    dx_r, dy_r = 12.2, -6.4
    ox, oy = 52.0, 232.0
    max_bh = 94.0 * height_scale

    def pt(col: float, row: float) -> tuple[float, float]:
        return ox + col * dx_c + row * dx_r, oy + col * dy_c + row * dy_r

    # Back-to-front painter's order: draw highest row (farthest back) first, col 0 -> n_weeks
    buildings = []
    best_coord = None
    best_val = -1
    best_date_str = ""

    # Pre-shift to make sure tallest peak fits inside stage
    for row in range(6, -1, -1):
        for col, wk in enumerate(weeks):
            day = next((d for d in wk if d["weekday"] == row), None)
            if not day:
                continue
            count = day["count"]
            bx, by = pt(col, row)
            # Diamond corners (top/bottom/left/right)
            p0 = (bx, by)
            p1 = (bx + dx_c * 0.88, by + dy_c * 0.88)
            p2 = (bx + dx_c * 0.88 + dx_r * 0.88, by + dy_c * 0.88 + dy_r * 0.88)
            p3 = (bx + dx_r * 0.88, by + dy_r * 0.88)

            base_col = gradient_stop(col / max(1, n_weeks - 1))
            if count <= 0:
                pts_flat = " ".join(f"{x:.1f},{y:.1f}" for x, y in (p0, p1, p2, p3))
                buildings.append(
                    f'<polygon points="{pts_flat}" fill="#1e293b" fill-opacity="0.55" stroke="#0f172a" stroke-width="0.4"/>'
                )
            else:
                # Non-linear height curve so 1..5 commits still look visibly different
                bh = 8.0 + (math.sqrt(count) / math.sqrt(max_count)) * max_bh
                top_c = lighten(base_col, 0.24)
                left_c = base_col
                right_c = darken(base_col, 0.62)

                tp0 = (p0[0], p0[1] - bh)
                tp1 = (p1[0], p1[1] - bh)
                tp2 = (p2[0], p2[1] - bh)
                tp3 = (p3[0], p3[1] - bh)

                top_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (tp0, tp1, tp2, tp3))
                front_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (p0, p1, tp1, tp0))
                side_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (p1, p2, tp2, tp1))

                delay = round(0.014 * col + 0.03 * (6 - row), 2)
                buildings.append(
                    f'<g class="bldg" style="animation-delay:{delay}s">'
                    f'<polygon points="{side_pts}" fill="{right_c}"/>'
                    f'<polygon points="{front_pts}" fill="{left_c}"/>'
                    f'<polygon points="{top_pts}" fill="{top_c}"/>'
                    f'</g>'
                )

                if count > best_val:
                    best_val = count
                    cx_top = (tp0[0] + tp2[0]) / 2
                    cy_top = (tp0[1] + tp2[1]) / 2
                    best_coord = (cx_top, cy_top)
                    try:
                        d_obj = dt.date.fromisoformat(day["date"])
                        best_date_str = d_obj.strftime("%d %b %Y")
                    except ValueError:
                        best_date_str = day["date"]

    # Best day callout pin
    callout_svg = ""
    if best_coord and best_val > 0:
        bx, by = best_coord
        lx = min(392.0, max(120.0, bx + 24))
        ly = max(112.0, by - 44)
        callout_svg = f"""
  <g>
    <circle cx="{bx:.1f}" cy="{by:.1f}" r="7" fill="{accent}" fill-opacity="0.28">
      <animate attributeName="r" values="5;12;5" dur="2.4s" repeatCount="indefinite"/>
      <animate attributeName="fill-opacity" values="0.45;0.05;0.45" dur="2.4s" repeatCount="indefinite"/>
    </circle>
    <circle cx="{bx:.1f}" cy="{by:.1f}" r="3.5" fill="{accent}"/>
    <path d="M {bx:.1f},{by:.1f} L {lx - 6:.1f},{ly + 14:.1f} L {lx + 4:.1f},{ly + 14:.1f}" fill="none" stroke="{accent}" stroke-width="1" stroke-dasharray="3 2"/>
    <rect x="{lx + 4:.1f}" y="{ly - 6:.1f}" width="154" height="36" rx="8" fill="#0f172a" fill-opacity="0.92" stroke="{accent}" stroke-opacity="0.55" stroke-width="1"/>
    <text class="mono" x="{lx + 14:.1f}" y="{ly + 9:.1f}" font-size="9.5" fill="{accent}">best day · {esc(best_date_str)}</text>
    <text class="sans" x="{lx + 14:.1f}" y="{ly + 24:.1f}" font-size="11.5" font-weight="700" fill="#f8fafc">{best_val} contributions</text>
  </g>"""

    # Right side stat cards (2x3)
    stat_items = [
        ("commits", f"{stats['commits']:,}", "12 months"),
        ("pull requests", f"{stats['prs']:,}", "12 months"),
        ("stars earned", f"{stats['stars']:,}", "all repos"),
        ("forks", f"{stats['forks']:,}", "all repos"),
        ("public repos", f"{stats['public_repos']:,}", "owned"),
        ("best streak", f"{stats['best_streak']:,}", "days in a row"),
    ]
    stat_cards = []
    sx0, sy0 = 588, 38
    cw, ch, gapx, gapy = 128, 72, 10, 10
    for i, (label, val, sub) in enumerate(stat_items):
        r, c = divmod(i, 2)
        cx = sx0 + c * (cw + gapx)
        cy = sy0 + r * (ch + gapy)
        stat_cards.append(
            f'<rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" rx="12" fill="#0f172a" fill-opacity="0.72" stroke="#ffffff" stroke-opacity="0.09" stroke-width="1"/>'
            f'<text class="sans" x="{cx + 14}" y="{cy + 21}" font-size="10.5" font-weight="600" fill="#94a3b8">{esc(label)}</text>'
            f'<text class="sans" x="{cx + 14}" y="{cy + 46}" font-size="22" font-weight="800" fill="#f8fafc">{esc(val)}</text>'
            f'<text class="mono" x="{cx + 14}" y="{cy + 61}" font-size="9.5" fill="#64748b">{esc(sub)}</text>'
        )

    # Top Languages Donut Chart
    donut_x, donut_y = 634, 380
    radius = 36
    circ = 2 * math.pi * radius
    offset = 0.0
    donut_arcs = []
    legend_rows = []
    for i, lg in enumerate(stats["top_languages"]):
        seg_len = max(2.0, (lg["pct"] / 100.0) * circ)
        donut_arcs.append(
            f'<circle cx="{donut_x}" cy="{donut_y}" r="{radius}" fill="none" stroke="{lg["color"]}" '
            f'stroke-width="11" stroke-dasharray="{seg_len:.2f} {circ:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {donut_x} {donut_y})"/>'
        )
        offset += seg_len
        ly = 338 + i * 19
        legend_rows.append(
            f'<circle cx="694" cy="{ly - 3}" r="4" fill="{lg["color"]}"/>'
            f'<text class="sans" x="704" y="{ly}" font-size="11" font-weight="600" fill="#e2e8f0">{esc(lg["name"])}</text>'
            f'<text class="mono" x="842" y="{ly}" text-anchor="end" font-size="10.5" fill="#94a3b8">{lg["pct"]:.1f}%</text>'
        )

    demo_tag = " · preview data" if stats.get("source") == "demo" else ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="3D contribution city">
  <defs>
    <linearGradient id="cbg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#050811"/>
      <stop offset="55%" stop-color="#0a0f1e"/>
      <stop offset="100%" stop-color="#05070e"/>
    </linearGradient>
    <radialGradient id="cglow" cx="32%" cy="62%" r="48%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0.1"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="waveBeam" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0"/>
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0.11"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
      <animate attributeName="x1" values="-40%;110%" dur="6s" repeatCount="indefinite"/>
      <animate attributeName="x2" values="0%;150%" dur="6s" repeatCount="indefinite"/>
    </linearGradient>
    <clipPath id="cityClip">
      <rect width="{w}" height="{h}" rx="18"/>
    </clipPath>
  </defs>
  <style>
    .sans {{ font-family: ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
    @keyframes rise {{
      0% {{ opacity: 0.25; transform: translateY(14px); }}
      100% {{ opacity: 1; transform: translateY(0px); }}
    }}
    .bldg {{
      animation: rise 0.9s cubic-bezier(0.22, 1, 0.36, 1) both;
    }}
  </style>

  <g clip-path="url(#cityClip)">
    <rect width="{w}" height="{h}" fill="url(#cbg)"/>
    <rect width="{w}" height="{h}" fill="url(#cglow)"/>

    <!-- Header -->
    <text class="mono" x="34" y="42" font-size="13" font-weight="600" fill="{accent}">~/year-in-code</text>
    <text class="sans" x="34" y="79" font-size="34" font-weight="800" fill="#f8fafc">{stats['total_contributions']:,}</text>
    <text class="sans" x="34" y="99" font-size="12.5" fill="#94a3b8">contributions in the last 12 months · {stats['active_days']} active days</text>

    <!-- 3D Isometric City -->
    <g>{''.join(buildings)}</g>
    <rect x="28" y="110" width="536" height="330" fill="url(#waveBeam)" style="pointer-events:none"/>
    {callout_svg}

    <!-- Stats Cards -->
    {''.join(stat_cards)}

    <!-- Top Languages Card -->
    <rect x="588" y="294" width="266" height="162" rx="14" fill="#0f172a" fill-opacity="0.72" stroke="#ffffff" stroke-opacity="0.09" stroke-width="1"/>
    <text class="sans" x="604" y="317" font-size="12" font-weight="700" fill="#f8fafc">Top languages</text>
    <text class="mono" x="842" y="317" text-anchor="end" font-size="10" fill="#64748b">by code size</text>
    {''.join(donut_arcs)}
    <text class="sans" x="{donut_x}" y="{donut_y - 2}" text-anchor="middle" font-size="15" font-weight="800" fill="#f8fafc">{stats['total_languages']}</text>
    <text class="mono" x="{donut_x}" y="{donut_y + 11}" text-anchor="middle" font-size="8.5" fill="#94a3b8">langs</text>
    {''.join(legend_rows)}

    <!-- Footer -->
    <text class="mono" x="34" y="472" font-size="10.5" fill="#64748b">one building per day · taller = more contributions · updated {esc(stats['updated'])}{demo_tag}</text>
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="17.5" fill="none" stroke="#ffffff" stroke-opacity="0.1" stroke-width="1.5"/>
</svg>
"""


def render_fish_tank(cfg: dict[str, Any], stats: dict[str, Any]) -> str:
    w, h = 880, 198
    accent = cfg["accent"]
    dur = float(cfg.get("fish_duration_seconds", 36))
    weeks = stats["weeks"]

    # Grid layout
    cols = len(weeks)
    rows = 7
    cell = 14.5
    step = cell
    grid_w = cols * step
    gx0 = (w - grid_w) / 2.0
    gy0 = 49.0

    # Build lookup of cell states
    max_c = max((d["count"] for wk in weeks for d in wk), default=1) or 1
    cells: dict[tuple[int, int], int] = {}
    for c_idx, wk in enumerate(weeks):
        for d in wk:
            r_idx = d["weekday"]
            cells[(c_idx, r_idx)] = d["count"]

    # Build serpentine order of empty cells so the fish travels smoothly across rows
    ordered_empty: list[tuple[int, int]] = []
    for r_idx in range(rows):
        row_cells = [
            (c_idx, r_idx) for c_idx in range(cols) if cells.get((c_idx, r_idx), -1) == 0
        ]
        if r_idx % 2 == 1:
            row_cells.reverse()
        ordered_empty.extend(row_cells)

    # Sample keyframes so SVG stays compact & super smooth
    max_stops = 85
    if len(ordered_empty) > max_stops:
        step_pick = len(ordered_empty) / max_stops
        fish_stops = [ordered_empty[int(i * step_pick)] for i in range(max_stops)]
        fish_stops.append(ordered_empty[-1])
    elif ordered_empty:
        fish_stops = ordered_empty
    else:
        fish_stops = [(0, 3), (cols - 1, 3)]

    def cell_center(c_idx: int, r_idx: int) -> tuple[float, float]:
        return gx0 + c_idx * step + cell / 2.0, gy0 + r_idx * step + cell / 2.0

    # Map each empty cell to the normalized time [0..0.95] when the fish passes it
    eat_time: dict[tuple[int, int], float] = {}
    total_e = max(1, len(ordered_empty))
    for i, coord in enumerate(ordered_empty):
        eat_time[coord] = (i / total_e) * 0.94

    # Draw contribution blocks and food dots
    grid_svg = []
    for c_idx, wk in enumerate(weeks):
        for d in wk:
            r_idx = d["weekday"]
            cnt = d["count"]
            x = gx0 + c_idx * step + 1.8
            y = gy0 + r_idx * step + 1.8
            size = cell - 3.6
            if cnt > 0:
                ratio = min(1.0, math.sqrt(cnt) / math.sqrt(max_c))
                if ratio < 0.34:
                    fill = "#166534"
                elif ratio < 0.62:
                    fill = "#4ade80"
                elif ratio < 0.85:
                    fill = "#a3e635"
                else:
                    fill = accent
                grid_svg.append(
                    f'<rect x="{x:.1f}" y="{y:.1f}" width="{size:.1f}" height="{size:.1f}" rx="2.6" fill="{fill}"/>'
                )
            else:
                cx, cy = cell_center(c_idx, r_idx)
                t_eat = eat_time.get((c_idx, r_idx), 0.5)
                t_hide = min(0.96, t_eat + 0.015)
                grid_svg.append(
                    f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.2" fill="#93c5fd" fill-opacity="0.85">'
                    f'<animate attributeName="opacity" values="1;1;0;0;1" '
                    f'keyTimes="0;{t_eat:.3f};{t_hide:.3f};0.97;1" dur="{dur:.1f}s" repeatCount="indefinite"/>'
                    f'</circle>'
                )

    # Build fish motion path + flip orientation when swimming left
    tx_vals = []
    sx_vals = []
    kt_vals = []
    n_stops = len(fish_stops)
    for i, (c_idx, r_idx) in enumerate(fish_stops):
        cx, cy = cell_center(c_idx, r_idx)
        tx_vals.append(f"{cx:.1f} {cy:.1f}")
        kt_vals.append(f"{(i / max(1, n_stops - 1)) * 0.94:.3f}")
        facing = 1 if (r_idx % 2 == 0) else -1
        sx_vals.append(f"{facing} 1")
    # Loop back smoothly
    fx0, fy0 = cell_center(*fish_stops[0])
    tx_vals.append(f"{fx0:.1f} {fy0:.1f}")
    sx_vals.append("1 1")
    kt_vals.append("1")

    # Ambient bubbles
    bubbles = []
    for bx, r, bdur, delay in [(112, 3, 5.2, 0), (290, 4, 6.4, 1.4), (520, 2.5, 4.8, 0.7), (735, 3.5, 6.0, 2.1)]:
        bubbles.append(
            f'<circle cx="{bx}" cy="158" r="{r}" fill="none" stroke="#bae6fd" stroke-opacity="0.35" stroke-width="1">'
            f'<animate attributeName="cy" values="158;46" begin="{delay}s" dur="{bdur}s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;0.55;0" begin="{delay}s" dur="{bdur}s" repeatCount="indefinite"/>'
            f'</circle>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Contribution fish tank">
  <defs>
    <linearGradient id="fbg" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#071226"/>
      <stop offset="60%" stop-color="#0a1931"/>
      <stop offset="100%" stop-color="#040914"/>
    </linearGradient>
    <linearGradient id="fishGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#fb923c"/>
      <stop offset="100%" stop-color="#f97316"/>
    </linearGradient>
    <clipPath id="tankClip">
      <rect width="{w}" height="{h}" rx="16"/>
    </clipPath>
  </defs>
  <style>
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
    .sans {{ font-family: ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; }}
    @keyframes wag {{ 0%, 100% {{ transform: rotate(-10deg); }} 50% {{ transform: rotate(10deg); }} }}
    .tail {{ transform-origin: -9px 0px; animation: wag 0.45s ease-in-out infinite; }}
  </style>

  <g clip-path="url(#tankClip)">
    <rect width="{w}" height="{h}" fill="url(#fbg)"/>
    <text class="mono" x="28" y="30" font-size="13" font-weight="600" fill="{accent}">~/fish-tank</text>
    <text class="mono" x="{w - 28}" y="30" text-anchor="end" font-size="11.5" fill="#7dd3fc">the fish only eats empty days. the commits stay.</text>

    <!-- Contribution grid & food dots -->
    <g>{''.join(grid_svg)}</g>

    <!-- Bubbles -->
    {''.join(bubbles)}

    <!-- Swimming fish -->
    <g>
      <animateTransform attributeName="transform" type="translate" values="{';'.join(tx_vals)}" keyTimes="{';'.join(kt_vals)}" dur="{dur:.1f}s" repeatCount="indefinite"/>
      <g>
        <animateTransform attributeName="transform" type="scale" values="{';'.join(sx_vals)}" keyTimes="{';'.join(kt_vals)}" dur="{dur:.1f}s" repeatCount="indefinite"/>
        <path class="tail" d="M -8,0 L -16,-7 L -14,0 L -16,7 Z" fill="#fb923c"/>
        <ellipse cx="0" cy="0" rx="10" ry="6.5" fill="url(#fishGrad)"/>
        <path d="M -2,-6 C 2,-10 5,-8 4,-5" fill="#fed7aa"/>
        <rect x="-2" y="-5.8" width="2.6" height="11.6" rx="1" fill="#ffffff" fill-opacity="0.9"/>
        <circle cx="5.5" cy="-1.6" r="1.7" fill="#0f172a"/>
        <circle cx="6.0" cy="-2.1" r="0.6" fill="#ffffff"/>
      </g>
    </g>

    <!-- Footer -->
    <text class="mono" x="28" y="178" font-size="11" fill="#94a3b8">{stats['active_days']} active days · {stats['total_contributions']:,} contributions · {stats['empty_days']} empty days of fish food</text>
    <text class="mono" x="{w - 28}" y="178" text-anchor="end" font-size="11" fill="{accent}">refilled daily</text>
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="15.5" fill="none" stroke="#ffffff" stroke-opacity="0.1" stroke-width="1.4"/>
</svg>
"""


def render_activity_graph(cfg: dict[str, Any], stats: dict[str, Any]) -> str:
    """Smooth neon last-30-days contribution activity line graph (pure SVG + SMIL)."""
    w, h = 880, 296
    accent = cfg["accent"]
    accent2 = cfg["accent_secondary"]

    # Flatten calendar days and take the last 30 days
    flat = [d for wk in stats["weeks"] for d in wk]
    recent = flat[-30:] if len(flat) >= 30 else flat
    if not recent:
        recent = [{"date": dt.date.today().isoformat(), "count": 0, "weekday": 0}]

    counts = [int(d["count"]) for d in recent]
    total_30 = sum(counts)
    active_30 = sum(1 for c in counts if c > 0)
    avg_30 = total_30 / max(1, len(counts))
    peak_val = max(counts)
    peak_idx = counts.index(peak_val)
    y_max = max(4, int(math.ceil(peak_val / 4.0) * 4))

    # Plot box (generous top headroom so peak pill never overlaps the peak dot)
    pl, pr, pt_y, pb = 54.0, 34.0, 96.0, 48.0
    pw = w - pl - pr
    ph = h - pt_y - pb
    n = len(recent)

    def x_at(i: int) -> float:
        return pl + (i / max(1, n - 1)) * pw

    def y_at(v: float) -> float:
        return pt_y + ph - (v / y_max) * ph

    pts = [(x_at(i), y_at(c)) for i, c in enumerate(counts)]

    # Smooth monotone-ish cubic Bezier curve (clamped to plot baseline/top so zero overshoot!)
    if len(pts) == 1:
        line_d = f"M {pts[0][0]:.1f},{pts[0][1]:.1f}"
    else:
        segs = [f"M {pts[0][0]:.1f},{pts[0][1]:.1f}"]
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            dx = (x1 - x0) * 0.42
            cp1x, cp1y = x0 + dx, y0
            cp2x, cp2y = x1 - dx, y1
            segs.append(f"C {cp1x:.1f},{cp1y:.1f} {cp2x:.1f},{cp2y:.1f} {x1:.1f},{y1:.1f}")
        line_d = " ".join(segs)

    area_d = f"{line_d} L {pts[-1][0]:.1f},{pt_y + ph:.1f} L {pts[0][0]:.1f},{pt_y + ph:.1f} Z"

    # Y-axis horizontal gridlines & labels
    grid_svg = []
    for step_i in range(5):
        val = int(round((y_max / 4.0) * step_i))
        gy = y_at(val)
        grid_svg.append(
            f'<line x1="{pl:.1f}" y1="{gy:.1f}" x2="{w - pr:.1f}" y2="{gy:.1f}" '
            f'stroke="#ffffff" stroke-opacity="0.07" stroke-width="1" stroke-dasharray="4 5"/>'
        )
        grid_svg.append(
            f'<text class="mono" x="{pl - 12:.1f}" y="{gy + 3.5:.1f}" text-anchor="end" '
            f'font-size="10.5" fill="#64748b">{val}</text>'
        )

    # X-axis date labels (evenly spaced + last day)
    x_labels = []
    label_indices = sorted(set([0, 5, 10, 15, 20, 25, n - 1]))
    for idx in label_indices:
        if 0 <= idx < n:
            try:
                lbl = dt.date.fromisoformat(recent[idx]["date"]).strftime("%d %b")
            except ValueError:
                lbl = recent[idx]["date"][-5:]
            anchor = "start" if idx == 0 else ("end" if idx == n - 1 else "middle")
            x_labels.append(
                f'<text class="mono" x="{x_at(idx):.1f}" y="{h - 20}" text-anchor="{anchor}" '
                f'font-size="10.5" fill="#64748b">{esc(lbl)}</text>'
            )

    # Data point dots
    dots_svg = []
    for i, (px, py) in enumerate(pts):
        c = counts[i]
        if c == 0:
            continue
        r = 4.6 if i == peak_idx else 3.0
        fill = accent if i == peak_idx else accent2
        dots_svg.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r}" fill="{fill}" stroke="#070b14" stroke-width="1.5"/>'
        )

    # Peak day callout pill (never covers the peak dot!)
    pkx, pky = pts[peak_idx]
    try:
        pk_date = dt.date.fromisoformat(recent[peak_idx]["date"]).strftime("%d %b")
    except ValueError:
        pk_date = recent[peak_idx]["date"]
    pill_w = 136
    if pkx > w - pr - 120:
        pill_x = pkx - pill_w - 16
        pill_y = max(pt_y - 12, pky - 13)
    elif pkx < pl + 120:
        pill_x = pkx + 16
        pill_y = max(pt_y - 12, pky - 13)
    else:
        pill_x = pkx - pill_w / 2
        pill_y = max(pt_y - 34, pky - 40)
    peak_svg = ""
    if peak_val > 0:
        peak_svg = f"""
    <circle cx="{pkx:.1f}" cy="{pky:.1f}" r="9" fill="{accent}" fill-opacity="0.28">
      <animate attributeName="r" values="6;14;6" dur="2.4s" repeatCount="indefinite"/>
      <animate attributeName="fill-opacity" values="0.48;0.06;0.48" dur="2.4s" repeatCount="indefinite"/>
    </circle>
    <rect x="{pill_x:.1f}" y="{pill_y:.1f}" width="{pill_w}" height="26" rx="13" fill="#0f172a" fill-opacity="0.94" stroke="{accent}" stroke-opacity="0.65" stroke-width="1.1"/>
    <text class="mono" x="{pill_x + pill_w / 2:.1f}" y="{pill_y + 17:.1f}" text-anchor="middle" font-size="10.5" font-weight="700" fill="{accent}">peak: {peak_val} · {esc(pk_date)}</text>"""

    # Header summary pills
    chips = [
        ("30d total", str(total_30), accent),
        ("daily avg", f"{avg_30:.1f}", accent2),
        ("active", f"{active_30}/{n}d", "#e2e8f0"),
    ]
    chips_svg = []
    cx = w - pr
    for label, val, col in reversed(chips):
        cw = max(84, (len(label) + len(val)) * 6.5 + 32)
        cx -= cw
        chips_svg.append(
            f'<rect x="{cx:.1f}" y="22" width="{cw:.1f}" height="34" rx="10" fill="#0f172a" fill-opacity="0.8" stroke="#ffffff" stroke-opacity="0.09" stroke-width="1"/>'
            f'<text class="mono" x="{cx + 12:.1f}" y="43" font-size="11" fill="#94a3b8">{esc(label)} </text>'
            f'<text class="mono" x="{cx + cw - 12:.1f}" y="43" text-anchor="end" font-size="12" font-weight="700" fill="{col}">{esc(val)}</text>'
        )
        cx -= 10

    demo_tag = " · preview data" if stats.get("source") == "demo" else ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="30-day activity line graph">
  <defs>
    <linearGradient id="agBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#050811"/>
      <stop offset="55%" stop-color="#0a0f1e"/>
      <stop offset="100%" stop-color="#05070e"/>
    </linearGradient>
    <linearGradient id="agLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{accent2}"/>
      <stop offset="58%" stop-color="{accent}"/>
      <stop offset="100%" stop-color="#4ade80"/>
    </linearGradient>
    <linearGradient id="agArea" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0.28"/>
      <stop offset="65%" stop-color="{accent2}" stop-opacity="0.08"/>
      <stop offset="100%" stop-color="{accent2}" stop-opacity="0"/>
    </linearGradient>
    <clipPath id="agClip">
      <rect width="{w}" height="{h}" rx="18"/>
    </clipPath>
    <filter id="agGlow" filterUnits="userSpaceOnUse" x="0" y="0" width="{w}" height="{h}">
      <feGaussianBlur stdDeviation="2.8" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>
  <style>
    .sans {{ font-family: ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
  </style>

  <g clip-path="url(#agClip)">
    <rect width="{w}" height="{h}" fill="url(#agBg)"/>
    <text class="mono" x="34" y="36" font-size="13" font-weight="600" fill="{accent}">~/activity-graph</text>
    <text class="sans" x="34" y="57" font-size="13" fill="#94a3b8">last {n} days contribution trend{demo_tag}</text>
    {''.join(chips_svg)}

    <!-- Grid -->
    {''.join(grid_svg)}
    {''.join(x_labels)}

    <!-- Area & Smooth Curve -->
    <path d="{area_d}" fill="url(#agArea)"/>
    <path d="{line_d}" fill="none" stroke="url(#agLine)" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" filter="url(#agGlow)"/>

    <!-- Points & Peak Callout -->
    {''.join(dots_svg)}
    {peak_svg}
  </g>
  <rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="17.5" fill="none" stroke="#ffffff" stroke-opacity="0.1" stroke-width="1.5"/>
</svg>
"""


def render_readme(cfg: dict[str, Any]) -> str:
    link_imgs = []
    for lk in cfg.get("links", []):
        link_imgs.append(
            f'  <a href="{esc(lk["url"])}"><img src="./assets/link-{lk["id"]}.svg" alt="{esc(lk["label"])}" width="198"/></a>'
        )
    links_block = "\n".join(link_imgs)

    projects = cfg.get("projects", [])
    proj_rows = []
    for i in range(0, len(projects), 2):
        row_cells = []
        for j in range(2):
            if i + j < len(projects):
                p = projects[i + j]
                row_cells.append(
                    f'    <td width="50%"><a href="{esc(p["url"])}"><img src="./assets/project-{i + j + 1}.svg" alt="{esc(p["name"])}" width="100%"/></a></td>'
                )
        proj_rows.append("  <tr>\n" + "\n".join(row_cells) + "\n  </tr>")
    projects_table = "<table>\n" + "\n".join(proj_rows) + "\n</table>"

    return f"""<div align="center">

<img src="./assets/hero.svg" alt="{esc(cfg['name'])}" width="100%"/>

<br/><br/>

<img src="./assets/about.svg" alt="About" width="100%"/>

<br/><br/>

<p align="center">
{links_block}
</p>

<br/>

<img src="./assets/city.svg" alt="3D contribution city" width="100%"/>

<br/><br/>

<img src="./assets/fish-tank.svg" alt="Contribution fish tank" width="100%"/>

<br/><br/>

<img src="./assets/activity-graph.svg" alt="30-day activity line graph" width="100%"/>

<br/><br/>

{projects_table}

<br/>

<img src="./assets/tools.svg" alt="Tools and stack" width="100%"/>

</div>
"""


def render_preview(cfg: dict[str, Any]) -> str:
    links_html = "".join(
        f'<a href="{esc(lk["url"])}" target="_blank"><img src="../assets/link-{lk["id"]}.svg" alt="{esc(lk["label"])}" width="200"></a>'
        for lk in cfg.get("links", [])
    )
    projs_html = "".join(
        f'<a href="{esc(p["url"])}" target="_blank"><img src="../assets/project-{i + 1}.svg" alt="{esc(p["name"])}"></a>'
        for i, p in enumerate(cfg.get("projects", []))
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{esc(cfg['name'])} — GitHub Profile Preview</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 36px 20px 64px;
      background: #0d1117;
      color: #c9d1d9;
      font-family: ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
    }}
    .wrap {{
      max-width: 896px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      gap: 18px;
    }}
    .bar {{
      font-size: 13px;
      color: #8b949e;
      padding-bottom: 10px;
      border-bottom: 1px solid #21262d;
    }}
    .bar b {{ color: #e6edf3; }}
    img {{ max-width: 100%; height: auto; display: block; border-radius: 14px; }}
    .links {{ display: flex; flex-wrap: wrap; gap: 12px; justify-content: center; }}
    .projects {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }}
    @media (max-width: 640px) {{ .projects {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="bar"><b>{esc(cfg['username'])}</b> / README.md &nbsp;·&nbsp; Local Preview</div>
    <img src="../assets/hero.svg" alt="Hero">
    <img src="../assets/about.svg" alt="About">
    <div class="links">{links_html}</div>
    <img src="../assets/city.svg" alt="3D City">
    <img src="../assets/fish-tank.svg" alt="Fish Tank">
    <img src="../assets/activity-graph.svg" alt="Activity Graph">
    <div class="projects">{projs_html}</div>
    <img src="../assets/tools.svg" alt="Tools">
  </div>
</body>
</html>
"""


def main() -> None:
    if not CONFIG_PATH.exists():
        print(f"ERROR: {CONFIG_PATH} not found.", file=sys.stderr)
        sys.exit(1)

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    username = cfg.get("username", "")

    if token and username and username != "YOUR_USERNAME":
        print(f"Fetching live GitHub stats for @{username} ...")
        stats = fetch_github_stats(username, token)
    else:
        print("No GITHUB_TOKEN (or placeholder username) — using preview demo data.")
        stats = make_demo_stats()

    (ASSETS_DIR / "hero.svg").write_text(render_hero(cfg), encoding="utf-8")
    (ASSETS_DIR / "about.svg").write_text(render_about(cfg), encoding="utf-8")
    (ASSETS_DIR / "tools.svg").write_text(render_tools(cfg), encoding="utf-8")
    (ASSETS_DIR / "city.svg").write_text(render_city(cfg, stats), encoding="utf-8")
    (ASSETS_DIR / "fish-tank.svg").write_text(
        render_fish_tank(cfg, stats), encoding="utf-8"
    )
    (ASSETS_DIR / "activity-graph.svg").write_text(
        render_activity_graph(cfg, stats), encoding="utf-8"
    )

    for lk in cfg.get("links", []):
        out = ASSETS_DIR / f"link-{lk['id']}.svg"
        out.write_text(render_link_button(lk, cfg["accent"]), encoding="utf-8")

    for i, proj in enumerate(cfg.get("projects", []), start=1):
        out = ASSETS_DIR / f"project-{i}.svg"
        out.write_text(render_project_card(proj, cfg["accent"], i), encoding="utf-8")

    (ROOT / "README.md").write_text(render_readme(cfg), encoding="utf-8")
    (PREVIEW_DIR / "index.html").write_text(render_preview(cfg), encoding="utf-8")

    print(f"Done! Generated SVGs in {ASSETS_DIR} and preview in {PREVIEW_DIR / 'index.html'}")


if __name__ == "__main__":
    main()
