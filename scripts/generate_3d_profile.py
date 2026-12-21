#!/usr/bin/env python3
"""Generate 3D isometric SVG assets for Nimish-Sharma-dev's GitHub Profile.

Fetches live user, repository, commit, PR, star, language, and contribution
calendar data via the GitHub GraphQL API (using GITHUB_TOKEN) and renders:
  - assets/hero-3d.svg        : 3D isometric hero stage with levitating cubes
  - assets/progress-3d.svg    : 3D records (max commits/PRs/stars/streak) & 12-mo 3D skyline
  - assets/repo-1..6.svg      : 3D extruded floating cards for top repositories

Also updates the <!-- TOP-REPOS:START --> ... <!-- TOP-REPOS:END --> block
in README.md so each 3D repository card links directly to its repository.
Zero third-party dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET


ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "assets"
README_PATH = ROOT_DIR / "README.md"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    bio
    location
    followers {
      totalCount
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalPullRequestReviewContributions
      totalRepositoryContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            date
          }
        }
      }
    }
    repositories(
      first: 100
      ownerAffiliations: OWNER
      isFork: false
      privacy: PUBLIC
      orderBy: { field: UPDATED_AT, direction: DESC }
    ) {
      totalCount
      nodes {
        name
        description
        url
        stargazerCount
        forkCount
        pushedAt
        updatedAt
        isArchived
        primaryLanguage {
          name
          color
        }
        pullRequests(states: [OPEN, CLOSED, MERGED]) {
          totalCount
        }
        languages(first: 8, orderBy: { field: SIZE, direction: DESC }) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
        defaultBranchRef {
          target {
            ... on Commit {
              history(first: 100) {
                totalCount
                nodes {
                  committedDate
                }
              }
            }
          }
        }
      }
    }
  }
}
"""

FONT_SANS = "'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, sans-serif"
FONT_MONO = "'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"

DEFAULT_LANG_COLORS = {
    "Python": "#3572A5",
    "TypeScript": "#3178C6",
    "JavaScript": "#F1E05A",
    "C++": "#F34B7D",
    "C": "#555555",
    "Kotlin": "#A97BFF",
    "Java": "#B07219",
    "Go": "#00ADD8",
    "Rust": "#DEA584",
    "HTML": "#E34C26",
    "CSS": "#563D7C",
    "Shell": "#89E051",
    "Jupyter Notebook": "#DA5B0B",
}


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def truncate(text: str | None, max_len: int) -> str:
    if not text:
        return "No description provided."
    clean = " ".join(text.strip().split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def wrap_lines(text: str, width: int = 72, max_lines: int = 2) -> list[str]:
    clean = " ".join((text or "").strip().split())
    if not clean:
        return ["No description provided."]
    words = clean.split(" ")
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if len(cand) <= width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
                if len(lines) == max_lines:
                    last = lines[-1]
                    lines[-1] = (last[: width - 1].rstrip() + "…") if len(last) >= width else (last + "…")
                    return lines
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: width - 1].rstrip() + "…"
    return lines


def fmt_num(n: int) -> str:
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)


def fetch_github_data(username: str, token: str) -> dict[str, Any]:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{username}-profile-3d-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    if "errors" in raw and not raw.get("data"):
        raise RuntimeError(f"GraphQL error: {raw['errors']}")
    user = raw["data"]["user"]
    if not user:
        raise RuntimeError(f"GitHub user '{username}' not found")
    return user


def build_preview_data(username: str) -> dict[str, Any]:
    """Build deterministic initial dataset from known workspace/repo metadata for offline preview."""
    today = dt.date(2026, 12, 10)
    weeks = []
    # Generate 52 weeks of realistic progression curve
    base_counts = [0, 0, 1, 0, 2, 1, 0, 3, 2, 1, 4, 2, 0, 1, 5, 3, 2, 6, 4, 2, 7, 5, 3, 8, 4, 6]
    start = today - dt.timedelta(days=52 * 7 - 1)
    idx = 0
    for w in range(52):
        days = []
        for d in range(7):
            cur = start + dt.timedelta(days=w * 7 + d)
            val = base_counts[(w + d) % len(base_counts)] if (w > 12 or d % 3 == 0) else 0
            if w > 38 and d in (1, 3, 5):
                val = (w - 35) % 8 + 2
            days.append({"contributionCount": val, "date": cur.isoformat()})
            idx += 1
        weeks.append({"contributionDays": days})

    sample_repos = [
        ("monte-carlo-quant", "Quantitative Monte Carlo simulation & stochastic pricing engine", "Python", "#3572A5", 2, 1, 42, 3),
        ("trading-rag", "Retrieval-augmented generation pipeline for financial & market research", "Python", "#3572A5", 1, 1, 35, 2),
        ("Stock-screener-dashboard", "Interactive quantitative equity screening and analytics dashboard", "TypeScript", "#3178C6", 1, 1, 28, 2),
        ("ai-latex-cli", "AI-powered CLI workflow to generate & compile structured LaTeX documents", "Python", "#3572A5", 0, 1, 24, 1),
        ("FlowStack", "Full-stack developer workflow & execution orchestration toolkit", "TypeScript", "#3178C6", 0, 0, 21, 1),
        ("Chess-bot", "Search & evaluation chess engine with tactical move pruning", "Python", "#3572A5", 0, 0, 19, 1),
    ]
    repo_nodes = []
    for i, (name, desc, lang, color, stars, forks, commits, prs) in enumerate(sample_repos):
        commit_nodes = []
        for c in range(commits):
            day_offset = (c * 5 + i * 3) % 180
            commit_nodes.append({"committedDate": (today - dt.timedelta(days=day_offset)).isoformat() + "T12:00:00Z"})
        repo_nodes.append(
            {
                "name": name,
                "description": desc,
                "url": f"https://github.com/{username}/{name}",
                "stargazerCount": stars,
                "forkCount": forks,
                "pushedAt": (today - dt.timedelta(days=i * 3)).isoformat() + "T10:00:00Z",
                "updatedAt": (today - dt.timedelta(days=i * 3)).isoformat() + "T10:00:00Z",
                "isArchived": False,
                "primaryLanguage": {"name": lang, "color": color},
                "pullRequests": {"totalCount": prs},
                "languages": {
                    "edges": [
                        {"size": 45000 - i * 3000, "node": {"name": lang, "color": color}},
                        {"size": 12000, "node": {"name": "JavaScript" if lang == "TypeScript" else "HTML", "color": "#F1E05A"}},
                    ]
                },
                "defaultBranchRef": {"target": {"history": {"totalCount": commits, "nodes": commit_nodes}}},
            }
        )

    return {
        "login": username,
        "name": "Nimish Sharma",
        "bio": "Undergrad builder @BMSIT&M",
        "location": "Bangalore, India",
        "followers": {"totalCount": 7},
        "contributionsCollection": {
            "totalCommitContributions": 148,
            "totalPullRequestContributions": 10,
            "totalIssueContributions": 2,
            "totalPullRequestReviewContributions": 4,
            "totalRepositoryContributions": 19,
            "restrictedContributionsCount": 0,
            "contributionCalendar": {
                "totalContributions": sum(
                    d["contributionCount"] for w in weeks for d in w["contributionDays"]
                ),
                "weeks": weeks,
            },
        },
        "repositories": {"totalCount": 19, "nodes": repo_nodes},
    }


def iso_cube_svg(
    cx: float,
    base_y: float,
    rx: float,
    ry: float,
    h: float,
    top_fill: str,
    left_fill: str,
    right_fill: str,
    stroke: str = "rgba(255,255,255,0.16)",
    shadow: bool = True,
    animate_rise: bool = False,
    delay_s: float = 0.0,
) -> str:
    """Return SVG markup for an extruded 3D isometric column/cube centered at (cx, base_y)."""
    # Base diamond vertices at base_y
    b_top = (cx, base_y - ry)
    b_right = (cx + rx, base_y)
    b_bot = (cx, base_y + ry)
    b_left = (cx - rx, base_y)

    # Top diamond vertices shifted up by h
    t_top = (cx, base_y - ry - h)
    t_right = (cx + rx, base_y - h)
    t_bot = (cx, base_y + ry - h)
    t_left = (cx - rx, base_y - h)

    parts: list[str] = []
    if shadow:
        sh = f"{cx + 3},{base_y - ry + 4} {cx + rx + 6},{base_y + 5} {cx + 3},{base_y + ry + 6} {cx - rx + 1},{base_y + 4}"
        parts.append(f'<polygon points="{sh}" fill="rgba(0,0,0,0.45)" />')

    left_pts = f"{t_left[0]:.1f},{t_left[1]:.1f} {t_bot[0]:.1f},{t_bot[1]:.1f} {b_bot[0]:.1f},{b_bot[1]:.1f} {b_left[0]:.1f},{b_left[1]:.1f}"
    right_pts = f"{t_bot[0]:.1f},{t_bot[1]:.1f} {t_right[0]:.1f},{t_right[1]:.1f} {b_right[0]:.1f},{b_right[1]:.1f} {b_bot[0]:.1f},{b_bot[1]:.1f}"
    top_pts = f"{t_top[0]:.1f},{t_top[1]:.1f} {t_right[0]:.1f},{t_right[1]:.1f} {t_bot[0]:.1f},{t_bot[1]:.1f} {t_left[0]:.1f},{t_left[1]:.1f}"

    anim = ""
    if animate_rise:
        anim = (
            f'<animateTransform attributeName="transform" type="translate" '
            f'from="0 {max(12, min(h, 40)):.1f}" to="0 0" dur="0.9s" begin="{delay_s:.2f}s" fill="freeze" />'
        )

    parts.append("<g>")
    if anim:
        parts.append(anim)
    parts.append(f'<polygon points="{left_pts}" fill="{left_fill}" stroke="{stroke}" stroke-width="0.7" stroke-linejoin="round" />')
    parts.append(f'<polygon points="{right_pts}" fill="{right_fill}" stroke="{stroke}" stroke-width="0.7" stroke-linejoin="round" />')
    parts.append(f'<polygon points="{top_pts}" fill="{top_fill}" stroke="rgba(255,255,255,0.28)" stroke-width="0.9" stroke-linejoin="round" />')
    parts.append("</g>")
    return "\n".join(parts)


def extruded_panel(
    x: float,
    y: float,
    w: float,
    h: float,
    depth: float = 10,
    rx: float = 14,
    face_fill: str = "url(#panelGrad)",
    bottom_fill: str = "#06090f",
    side_fill: str = "#090e17",
    border_stroke: str = "url(#borderGlow)",
) -> str:
    """Render a 3D bevel-extruded card slab with ambient shadow, right/bottom 3D walls, and top glass sheen."""
    # Offset right & bottom 3D extrusion
    dx = depth * 0.85
    dy = depth
    return f"""
  <!-- 3D Drop Shadow -->
  <rect x="{x + dx + 4:.1f}" y="{y + dy + 6:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" fill="rgba(0,0,0,0.55)" />
  <!-- 3D Extruded Back/Depth Slab -->
  <rect x="{x + dx:.1f}" y="{y + dy:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" fill="{bottom_fill}" stroke="#1c2536" stroke-width="1" />
  <!-- 3D Side Connector Fill -->
  <polygon points="{x + w - 4:.1f},{y + 8:.1f} {x + w + dx - 2:.1f},{y + dy + 8:.1f} {x + w + dx - 2:.1f},{y + h + dy - 6:.1f} {x + w - 4:.1f},{y + h - 6:.1f}" fill="{side_fill}" />
  <!-- Front 3D Card Face -->
  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx:.1f}" fill="{face_fill}" stroke="{border_stroke}" stroke-width="1.3" />
  <!-- Top Specular Edge -->
  <line x1="{x + rx:.1f}" y1="{y + 1.2:.1f}" x2="{x + w - rx:.1f}" y2="{y + 1.2:.1f}" stroke="rgba(255,255,255,0.22)" stroke-width="1.2" stroke-linecap="round" />
"""


def compute_metrics(user: dict[str, Any]) -> dict[str, Any]:
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]
    all_days: list[dict[str, Any]] = []
    for week in cal["weeks"]:
        for day in week["contributionDays"]:
            all_days.append(day)
    all_days.sort(key=lambda d: d["date"])

    # Streaks & Peak Day
    longest_streak = 0
    running = 0
    peak_day_count = 0
    peak_day_date = ""
    monthly_counts: dict[str, int] = defaultdict(int)

    for day in all_days:
        c = int(day["contributionCount"])
        date_str = day["date"]
        ym = date_str[:7]
        monthly_counts[ym] += c
        if c > peak_day_count:
            peak_day_count = c
            peak_day_date = date_str
        if c > 0:
            running += 1
            if running > longest_streak:
                longest_streak = running
        else:
            running = 0

    # Current streak (allowing today to be 0 if not yet committed today)
    current_streak = 0
    for idx, day in enumerate(reversed(all_days)):
        c = int(day["contributionCount"])
        if idx == 0 and c == 0:
            continue
        if c > 0:
            current_streak += 1
        else:
            break

    # Last 12 months sorted
    sorted_months = sorted(monthly_counts.items())[-12:]

    # Repository aggregation
    username = user["login"]
    repos_raw = [
        r
        for r in user["repositories"]["nodes"]
        if not r.get("isArchived") and r["name"].lower() != username.lower()
    ]

    total_stars = 0
    total_forks = 0
    total_repo_commits = 0
    total_repo_prs = 0

    max_commits_repo = ("—", 0)
    max_prs_repo = ("—", 0)
    max_stars_repo = ("—", 0)
    lang_bytes: dict[str, tuple[int, str]] = {}

    enriched_repos: list[dict[str, Any]] = []
    now_iso = dt.datetime.now(dt.timezone.utc)

    for r in repos_raw:
        stars = int(r.get("stargazerCount") or 0)
        forks = int(r.get("forkCount") or 0)
        prs = int((r.get("pullRequests") or {}).get("totalCount") or 0)
        branch_ref = r.get("defaultBranchRef") or {}
        target = branch_ref.get("target") or {}
        history = target.get("history") or {}
        commits = int(history.get("totalCount") or 0)
        commit_nodes = history.get("nodes") or []

        total_stars += stars
        total_forks += forks
        total_repo_commits += commits
        total_repo_prs += prs

        if commits > max_commits_repo[1]:
            max_commits_repo = (r["name"], commits)
        if prs > max_prs_repo[1]:
            max_prs_repo = (r["name"], prs)
        if stars > max_stars_repo[1]:
            max_stars_repo = (r["name"], stars)

        for edge in (r.get("languages") or {}).get("edges") or []:
            lname = edge["node"]["name"]
            lcolor = edge["node"].get("color") or DEFAULT_LANG_COLORS.get(lname, "#8b949e")
            prev_size, _ = lang_bytes.get(lname, (0, lcolor))
            lang_bytes[lname] = (prev_size + int(edge["size"]), lcolor)

        # Build 8-bucket recent activity sparkline from commit dates
        buckets = [0] * 8
        for cn in commit_nodes:
            d_str = cn.get("committedDate", "")[:10]
            try:
                c_date = dt.datetime.strptime(d_str, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
                days_ago = max(0, (now_iso - c_date).days)
                b_idx = 7 - min(7, days_ago // 21)
                buckets[b_idx] += 1
            except ValueError:
                pass
        if sum(buckets) == 0 and commits > 0:
            buckets[-1] = min(commits, 5)

        # Recency score
        pushed_str = (r.get("pushedAt") or r.get("updatedAt") or "")[:10]
        recency_pts = 0.0
        try:
            p_date = dt.datetime.strptime(pushed_str, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
            age_days = max(0, (now_iso - p_date).days)
            recency_pts = max(0.0, 20.0 - age_days * 0.15)
        except ValueError:
            pass

        score = stars * 14.0 + forks * 6.0 + prs * 5.0 + min(commits, 250) * 0.6 + recency_pts
        pl = r.get("primaryLanguage") or {}
        lang_name = pl.get("name") or "Code"
        lang_color = pl.get("color") or DEFAULT_LANG_COLORS.get(lang_name, "#39d353")

        enriched_repos.append(
            {
                "name": r["name"],
                "description": (r.get("description") or "").strip(),
                "url": r["url"],
                "stars": stars,
                "forks": forks,
                "commits": commits,
                "prs": prs,
                "lang": lang_name,
                "lang_color": lang_color,
                "buckets": buckets,
                "score": score,
                "pushed_at": pushed_str,
            }
        )

    enriched_repos.sort(key=lambda x: (-x["score"], -x["stars"], -x["commits"]))
    top_repos = enriched_repos[:6]

    total_bytes = sum(v[0] for v in lang_bytes.values()) or 1
    top_langs = sorted(
        [(name, size, color, size * 100.0 / total_bytes) for name, (size, color) in lang_bytes.items()],
        key=lambda x: -x[1],
    )[:5]

    return {
        "login": username,
        "name": user.get("name") or username,
        "location": "Bangalore, India",
        "total_contributions": int(cal["totalContributions"]),
        "total_commits_year": int(cc["totalCommitContributions"]),
        "total_prs_year": int(cc["totalPullRequestContributions"]),
        "total_issues_year": int(cc["totalIssueContributions"]),
        "total_reviews_year": int(cc["totalPullRequestReviewContributions"]),
        "total_repos": int(user["repositories"]["totalCount"]),
        "total_stars": total_stars,
        "total_forks": total_forks,
        "total_repo_commits": total_repo_commits,
        "total_repo_prs": total_repo_prs,
        "max_commits_repo": max_commits_repo,
        "max_prs_repo": max_prs_repo,
        "max_stars_repo": max_stars_repo,
        "peak_day": (peak_day_date, peak_day_count),
        "longest_streak": longest_streak,
        "current_streak": current_streak,
        "monthly": sorted_months,
        "top_langs": top_langs,
        "top_repos": top_repos,
    }


def render_hero_svg(metrics: dict[str, Any]) -> str:
    w, h = 1200, 310
    # Isometric perspective floor grid
    grid_lines = []
    for i in range(-6, 15):
        x1 = 620 + i * 38
        grid_lines.append(
            f'<line x1="{x1}" y1="290" x2="{x1 + 190}" y2="170" stroke="rgba(56,189,248,0.09)" stroke-width="1" />'
        )
    for j in range(0, 7):
        y = 180 + j * 18
        grid_lines.append(
            f'<line x1="560" y1="{y}" x2="1160" y2="{y}" stroke="rgba(57,211,83,0.08)" stroke-width="1" />'
        )

    # 3D isometric cluster of floating cubes on the right
    cubes = [
        # Base platform towers
        (850, 232, 34, 18, 42, "#26a641", "#187930", "#0f5220", True, 0.0, 4.0),
        (916, 250, 34, 18, 68, "#39d353", "#239a3b", "#156826", True, 0.3, 4.5),
        (982, 232, 34, 18, 52, "#38bdf8", "#0284c7", "#075985", True, 0.6, 3.8),
        (916, 212, 34, 18, 96, "#58e870", "#2ea043", "#196c2e", True, 0.2, 5.0),
        (1048, 250, 30, 16, 36, "#a855f7", "#7e22ce", "#581c87", True, 0.8, 4.2),
        (790, 250, 28, 15, 28, "#22d3ee", "#0891b2", "#155e75", True, 0.5, 3.6),
    ]
    cube_markup = []
    for cx, by, rx, ry, ch, tf, lf, rf, float_anim, delay, dur in cubes:
        cube = iso_cube_svg(cx, by, rx, ry, ch, tf, lf, rf, shadow=True)
        if float_anim:
            cube_markup.append(
                f'<g>{cube}<animateTransform attributeName="transform" type="translate" '
                f'values="0 0; 0 -8; 0 0" dur="{dur}s" begin="{delay}s" repeatCount="indefinite" /></g>'
            )
        else:
            cube_markup.append(cube)

    # 3D keycap badges (NO external weird links — pure 3D identity tags!)
    chips = [
        ("SYSTEMS", "#39d353", 64),
        ("QUANT", "#38bdf8", 184),
        ("AI / ML", "#a855f7", 290),
        ("FULL-STACK", "#f59e0b", 404),
    ]
    chip_markup = []
    for label, color, cx in chips:
        cw = 104 if label != "FULL-STACK" else 124
        chip_markup.append(
            f'<rect x="{cx + 3}" y="220" width="{cw}" height="32" rx="8" fill="#05080f" stroke="{color}" stroke-opacity="0.35" stroke-width="1" />'
            f'<rect x="{cx}" y="216" width="{cw}" height="32" rx="8" fill="#121a28" stroke="{color}" stroke-opacity="0.7" stroke-width="1.2" />'
            f'<circle cx="{cx + 15}" cy="232" r="3.5" fill="{color}" />'
            f'<text x="{cx + 26}" y="236" fill="#e6edf3" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" letter-spacing="0.8">{esc(label)}</text>'
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="heroBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0b101b" />
      <stop offset="55%" stop-color="#0d1522" />
      <stop offset="100%" stop-color="#09131c" />
    </linearGradient>
    <linearGradient id="borderGlow" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#39d353" stop-opacity="0.65" />
      <stop offset="50%" stop-color="#38bdf8" stop-opacity="0.55" />
      <stop offset="100%" stop-color="#a855f7" stop-opacity="0.55" />
    </linearGradient>
    <linearGradient id="titleGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ffffff" />
      <stop offset="65%" stop-color="#d2f8dc" />
      <stop offset="100%" stop-color="#7ee787" />
    </linearGradient>
    <radialGradient id="orbGreen" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#39d353" stop-opacity="0.28" />
      <stop offset="100%" stop-color="#39d353" stop-opacity="0" />
    </radialGradient>
    <radialGradient id="orbCyan" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.22" />
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0" />
    </radialGradient>
    <clipPath id="heroClip">
      <rect x="14" y="12" width="1162" height="278" rx="18" />
    </clipPath>
  </defs>

  {extruded_panel(14, 12, 1162, 278, depth=12, rx=18, face_fill="url(#heroBg)", border_stroke="url(#borderGlow)")}

  <g clip-path="url(#heroClip)">
    <circle cx="940" cy="140" r="240" fill="url(#orbGreen)" />
    <circle cx="1060" cy="210" r="210" fill="url(#orbCyan)" />
    <circle cx="180" cy="70" r="180" fill="url(#orbCyan)" />
    {"".join(grid_lines)}
  </g>

  <!-- 3D Isometric Floating Skyline Cluster -->
  {"".join(cube_markup)}

  <!-- Status Pill -->
  <rect x="64" y="42" width="338" height="28" rx="14" fill="rgba(57,211,83,0.10)" stroke="rgba(57,211,83,0.45)" stroke-width="1" />
  <circle cx="82" cy="56" r="4.5" fill="#39d353">
    <animate attributeName="opacity" values="1;0.35;1" dur="2.2s" repeatCount="indefinite" />
  </circle>
  <text x="96" y="60" fill="#7ee787" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" letter-spacing="1.1">UNDERGRAD BUILDER @ BMSIT&amp;M • BLR</text>

  <!-- 3D Extruded Display Title -->
  <text x="69" y="135" fill="#052e16" font-family="{FONT_SANS}" font-size="54" font-weight="900" letter-spacing="1.5">NIMISH SHARMA</text>
  <text x="66" y="132" fill="#14532d" font-family="{FONT_SANS}" font-size="54" font-weight="900" letter-spacing="1.5">NIMISH SHARMA</text>
  <text x="64" y="129" fill="url(#titleGrad)" font-family="{FONT_SANS}" font-size="54" font-weight="900" letter-spacing="1.5">NIMISH SHARMA</text>

  <text x="66" y="170" fill="#9fb0c7" font-family="{FONT_SANS}" font-size="17" font-weight="500">"Clone my repos, innovate, and tell me about it."  •  @{esc(metrics['login'])}</text>
  <text x="66" y="196" fill="#6e8099" font-family="{FONT_MONO}" font-size="13">{metrics['total_repos']} PUBLIC REPOS  |  {metrics['total_contributions']} CONTRIBUTIONS (1Y)  |  {metrics['total_stars']} STARS</text>

  {"".join(chip_markup)}
</svg>
"""
    return svg


def render_progress_svg(metrics: dict[str, Any]) -> str:
    w, h = 1200, 620
    # 4 Top 3D Record Pillars
    mc_name, mc_val = metrics["max_commits_repo"]
    mp_name, mp_val = metrics["max_prs_repo"]
    ms_name, ms_val = metrics["max_stars_repo"]
    peak_date, peak_val = metrics["peak_day"]

    records = [
        {
            "title": "MAX COMMITS",
            "value": f"{mc_val}",
            "unit": "commits",
            "sub": f"Top Repo: {truncate(mc_name, 19)}",
            "foot": f"All-Time Repo Total: {metrics['total_repo_commits']}",
            "accent": "#39d353",
            "left": "#1c7d32",
            "right": "#114d1f",
            "top": "#4ee369",
        },
        {
            "title": "MAX PRs & MERGES",
            "value": f"{max(mp_val, metrics['total_prs_year'])}",
            "unit": "PRs",
            "sub": f"Peak Repo: {truncate(mp_name, 18)} ({mp_val})",
            "foot": f"1Y PRs: {metrics['total_prs_year']}  •  Reviews: {metrics['total_reviews_year']}",
            "accent": "#38bdf8",
            "left": "#0284c7",
            "right": "#075985",
            "top": "#5cd0ff",
        },
        {
            "title": "MAX STARS",
            "value": f"{ms_val}",
            "unit": "stars",
            "sub": f"Top Repo: {truncate(ms_name, 19)}",
            "foot": f"Total Stars: {metrics['total_stars']}  •  Forks: {metrics['total_forks']}",
            "accent": "#f59e0b",
            "left": "#b45309",
            "right": "#78350f",
            "top": "#fbbf24",
        },
        {
            "title": "PEAK STREAK & DAY",
            "value": f"{metrics['longest_streak']}d",
            "unit": "streak",
            "sub": f"Best Day: {peak_val} ({peak_date or '—'})",
            "foot": f"Active Streak: {metrics['current_streak']} days",
            "accent": "#a855f7",
            "left": "#7e22ce",
            "right": "#581c87",
            "top": "#c084fc",
        },
    ]

    card_w = 270
    card_h = 152
    gap = 22
    start_x = 34
    cards_markup = []
    for i, rec in enumerate(records):
        cx = start_x + i * (card_w + gap)
        cy = 74
        cards_markup.append(
            extruded_panel(cx, cy, card_w, card_h, depth=9, rx=14, face_fill="url(#miniCardGrad)", border_stroke=rec["accent"])
        )
        # Mini 3D isometric trophy cube inside each card
        cards_markup.append(
            iso_cube_svg(cx + card_w - 38, cy + 56, 16, 9, 22, rec["top"], rec["left"], rec["right"], shadow=True)
        )
        cards_markup.append(
            f'<text x="{cx + 18}" y="{cy + 28}" fill="{rec["accent"]}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.1">{esc(rec["title"])}</text>'
            f'<text x="{cx + 18}" y="{cy + 78}" fill="#ffffff" font-family="{FONT_SANS}" font-size="38" font-weight="900">{esc(rec["value"])}</text>'
            f'<text x="{cx + 18 + len(rec["value"]) * 23 + 8}" y="{cy + 76}" fill="#8b949e" font-family="{FONT_MONO}" font-size="13">{esc(rec["unit"])}</text>'
            f'<text x="{cx + 18}" y="{cy + 108}" fill="#d0d7de" font-family="{FONT_SANS}" font-size="13" font-weight="600">{esc(rec["sub"])}</text>'
            f'<text x="{cx + 18}" y="{cy + 132}" fill="#7d8590" font-family="{FONT_MONO}" font-size="11">{esc(rec["foot"])}</text>'
        )

    # 12-Month 3D Isometric Progression Skyline (left bottom panel)
    sky_x, sky_y, sky_w, sky_h = 34, 256, 738, 326
    sky_markup = [
        extruded_panel(sky_x, sky_y, sky_w, sky_h, depth=10, rx=16, face_fill="url(#miniCardGrad)", border_stroke="rgba(57,211,83,0.45)")
    ]
    sky_markup.append(
        f'<text x="{sky_x + 22}" y="{sky_y + 32}" fill="#e6edf3" font-family="{FONT_SANS}" font-size="16" font-weight="800">3D MONTHLY PROGRESSION SKYLINE</text>'
        f'<text x="{sky_x + sky_w - 22}" y="{sky_y + 32}" text-anchor="end" fill="#7ee787" font-family="{FONT_MONO}" font-size="12">LAST 12 MONTHS ACTIVITY</text>'
    )
    # 3D isometric ground base strip
    months = metrics["monthly"]
    max_m = max((v for _, v in months), default=1) or 1
    # Draw subtle horizontal reference grid lines
    for g in range(4):
        gy = sky_y + 92 + g * 46
        sky_markup.append(
            f'<line x1="{sky_x + 26}" y1="{gy}" x2="{sky_x + sky_w - 26}" y2="{gy}" stroke="rgba(255,255,255,0.06)" stroke-dasharray="4 4" />'
        )

    num_m = max(1, len(months))
    col_step = (sky_w - 92) / max(1, num_m - 1) if num_m > 1 else 0
    for idx, (ym, val) in enumerate(months):
        bx = sky_x + 54 + idx * col_step
        # Slight isometric stagger so skyline has true depth
        by = sky_y + 264 - (idx % 2) * 4
        bar_h = max(10.0, (val / max_m) * 150.0)
        ratio = val / max_m
        if ratio >= 0.75:
            tf, lf, rf = "#58e870", "#2ea043", "#196c2e"
        elif ratio >= 0.45:
            tf, lf, rf = "#39d353", "#238636", "#14532d"
        elif ratio > 0:
            tf, lf, rf = "#38bdf8", "#0284c7", "#075985"
        else:
            tf, lf, rf = "#2d3748", "#1f2937", "#111827"

        sky_markup.append(
            iso_cube_svg(bx, by, 18, 9, bar_h, tf, lf, rf, shadow=True, animate_rise=True, delay_s=idx * 0.05)
        )
        # Value label floating above 3D bar
        if val > 0:
            sky_markup.append(
                f'<text x="{bx:.1f}" y="{by - bar_h - 15:.1f}" text-anchor="middle" fill="#e6edf3" font-family="{FONT_MONO}" font-size="11" font-weight="700">{val}</text>'
            )
        try:
            m_lbl = dt.datetime.strptime(ym, "%Y-%m").strftime("%b")
        except ValueError:
            m_lbl = ym
        sky_markup.append(
            f'<text x="{bx:.1f}" y="{sky_y + 298}" text-anchor="middle" fill="#8b949e" font-family="{FONT_MONO}" font-size="11">{esc(m_lbl)}</text>'
        )

    # Right Bottom Panel: 3D Language Stack Prisms
    lang_x, lang_y, lang_w, lang_h = 796, 256, 366, 326
    lang_markup = [
        extruded_panel(lang_x, lang_y, lang_w, lang_h, depth=10, rx=16, face_fill="url(#miniCardGrad)", border_stroke="rgba(56,189,248,0.45)")
    ]
    lang_markup.append(
        f'<text x="{lang_x + 22}" y="{lang_y + 32}" fill="#e6edf3" font-family="{FONT_SANS}" font-size="16" font-weight="800">3D TECH PRISMS</text>'
        f'<text x="{lang_x + lang_w - 22}" y="{lang_y + 32}" text-anchor="end" fill="#38bdf8" font-family="{FONT_MONO}" font-size="12">CODEBASE SHARE</text>'
    )
    langs = metrics["top_langs"]
    max_pct = max((p for _, _, _, p in langs), default=100.0) or 100.0
    for i, (lname, _, lcolor, pct) in enumerate(langs):
        ly = lang_y + 72 + i * 48
        bar_max_w = lang_w - 52
        fill_w = max(24.0, (pct / max_pct) * bar_max_w)
        # 3D bevelled horizontal bar (top rim + front + bottom extrusion)
        lang_markup.append(
            f'<text x="{lang_x + 24}" y="{ly}" fill="#e6edf3" font-family="{FONT_SANS}" font-size="13" font-weight="700">{esc(lname)}</text>'
            f'<text x="{lang_x + lang_w - 24}" y="{ly}" text-anchor="end" fill="#8b949e" font-family="{FONT_MONO}" font-size="12">{pct:.1f}%</text>'
            f'<rect x="{lang_x + 24}" y="{ly + 8}" width="{bar_max_w:.1f}" height="14" rx="5" fill="#0c121e" stroke="#1e293b" stroke-width="1" />'
            f'<rect x="{lang_x + 26}" y="{ly + 11}" width="{fill_w:.1f}" height="14" rx="5" fill="rgba(0,0,0,0.45)" />'
            f'<rect x="{lang_x + 24}" y="{ly + 8}" width="{fill_w:.1f}" height="13" rx="5" fill="{lcolor}" stroke="rgba(255,255,255,0.28)" stroke-width="0.8" />'
            f'<line x1="{lang_x + 28}" y1="{ly + 10}" x2="{lang_x + 20 + fill_w:.1f}" y2="{ly + 10}" stroke="rgba(255,255,255,0.38)" stroke-width="1.4" stroke-linecap="round" />'
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="progBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#090d16" />
      <stop offset="100%" stop-color="#0d1420" />
    </linearGradient>
    <linearGradient id="miniCardGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#131c2e" />
      <stop offset="100%" stop-color="#0d1320" />
    </linearGradient>
    <linearGradient id="borderGlow" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#39d353" stop-opacity="0.55" />
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0.55" />
    </linearGradient>
  </defs>

  {extruded_panel(10, 8, 1172, 594, depth=12, rx=20, face_fill="url(#progBg)", border_stroke="url(#borderGlow)")}

  <text x="36" y="46" fill="#ffffff" font-family="{FONT_SANS}" font-size="20" font-weight="900" letter-spacing="0.6">PROJECT PROGRESSION &amp; ALL-TIME RECORDS</text>
  <text x="1162" y="45" text-anchor="end" fill="#8b949e" font-family="{FONT_MONO}" font-size="12">LIVE TELEMETRY • @{esc(metrics['login'])}</text>

  {"".join(cards_markup)}
  {"".join(sky_markup)}
  {"".join(lang_markup)}
</svg>
"""
    return svg


def render_repo_card_svg(repo: dict[str, Any], rank: int) -> str:
    w, h = 580, 138
    accent = repo["lang_color"] or "#8b949e"
    repo_name = truncate(repo["name"], 44)
    raw_desc = (repo.get("description") or "").strip()
    is_empty_desc = (not raw_desc) or raw_desc == "Crafted with code and curiosity."
    desc_lines = ["No description provided."] if is_empty_desc else wrap_lines(raw_desc, width=74, max_lines=2)
    desc_color = "#6e7681" if is_empty_desc else "#8b949e"

    # Format optional updated date
    updated_label = ""
    pushed_at = (repo.get("pushed_at") or "")[:10]
    if pushed_at:
        try:
            pd = dt.date.fromisoformat(pushed_at)
            updated_label = f"Updated {pd.strftime('%b %d, %Y')}"
        except ValueError:
            updated_label = ""

    # Octicon paths (GitHub Primer 16x16)
    repo_icon = (
        '<path fill="#8b949e" fill-rule="evenodd" d="M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75'
        'v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072'
        ' 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1v6.708A2.486 2.486 0 0 1 4.5 9h8ZM5 12.25'
        'a.25.25 0 0 1 .25-.25h3.5a.25.25 0 0 1 .25.25v3.25a.25.25 0 0 1-.4.2l-1.45-1.087a.249.249 0 0 0-.3 0'
        'L5.4 15.7a.25.25 0 0 1-.4-.2Z"/>'
    )
    star_icon = (
        '<path fill="#8b949e" fill-rule="evenodd" d="M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612'
        'a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 1-1.088.791L8 12.347l-3.766 1.98'
        'a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75'
        ' 0 0 1 8 .25Zm0 2.445L6.615 5.5a.75.75 0 0 1-.564.41l-3.097.45 2.24 2.184a.75.75 0 0 1 .216.664'
        'l-.528 3.084 2.769-1.456a.75.75 0 0 1 .698 0l2.77 1.456-.53-3.084a.75.75 0 0 1 .216-.664l2.24-2.183'
        '-3.096-.45a.75.75 0 0 1-.564-.41L8 2.694Z"/>'
    )
    fork_icon = (
        '<path fill="#8b949e" fill-rule="evenodd" d="M5 5.372v.878c0 .414.336.75.75.75h4.5a.75.75 0 0 0'
        ' .75-.75v-.878a2.25 2.25 0 1 1 1.5 0v.878a2.25 2.25 0 0 1-2.25 2.25h-1.5v2.128a2.251 2.251 0 1 1-1.5 0'
        'V8.5h-1.5A2.25 2.25 0 0 1 3.5 6.25v-.878a2.25 2.25 0 1 1 1.5 0ZM5 3.25a.75.75 0 1 0-1.5 0 .75.75'
        ' 0 0 0 1.5 0Zm6.75.75a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Zm-3 8.75a.75.75 0 1 0-1.5 0 .75.75 0 0 0 1.5 0Z"/>'
    )
    commit_icon = (
        '<path fill="#8b949e" fill-rule="evenodd" d="M11.93 8.5a4.002 4.002 0 0 1-7.86 0H.75a.75.75 0 0 1 0-1.5'
        'h3.32a4.002 4.002 0 0 1 7.86 0h3.32a.75.75 0 0 1 0 1.5Zm-1.43-.75a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Z"/>'
    )

    desc_svg_parts = []
    for i, line in enumerate(desc_lines):
        desc_svg_parts.append(
            f'<text x="22" y="{66 + i * 18}" fill="{desc_color}" font-family="{FONT_SANS}" font-size="13">{esc(line)}</text>'
        )
    desc_svg = "\n  ".join(desc_svg_parts)

    # Bottom metadata row positioned dynamically left-to-right (no overlaps, no pill boxes!)
    lang_name = repo["lang"] or "Code"
    stars = int(repo["stars"])
    forks = int(repo["forks"])
    commits = int(repo["commits"])
    commit_label = f"{commits} commit" if commits == 1 else f"{commits} commits"

    fx = 22.0
    footer_parts: list[str] = []
    # Language dot + label
    footer_parts.append(f'<circle cx="{fx + 5.5:.1f}" cy="112" r="5.5" fill="{esc(accent)}" />')
    footer_parts.append(
        f'<text x="{fx + 16:.1f}" y="116" fill="#8b949e" font-family="{FONT_SANS}" font-size="12">{esc(lang_name)}</text>'
    )
    fx += 16 + len(lang_name) * 6.8 + 18

    # Stars
    footer_parts.append(f'<g transform="translate({fx:.1f}, 105) scale(0.8125)">{star_icon}</g>')
    s_txt = str(stars)
    footer_parts.append(
        f'<text x="{fx + 17:.1f}" y="116" fill="#8b949e" font-family="{FONT_SANS}" font-size="12">{s_txt}</text>'
    )
    fx += 17 + len(s_txt) * 7.0 + 18

    # Forks
    footer_parts.append(f'<g transform="translate({fx:.1f}, 105) scale(0.8125)">{fork_icon}</g>')
    f_txt = str(forks)
    footer_parts.append(
        f'<text x="{fx + 17:.1f}" y="116" fill="#8b949e" font-family="{FONT_SANS}" font-size="12">{f_txt}</text>'
    )
    fx += 17 + len(f_txt) * 7.0 + 18

    # Commits
    footer_parts.append(f'<g transform="translate({fx:.1f}, 105) scale(0.8125)">{commit_icon}</g>')
    footer_parts.append(
        f'<text x="{fx + 18:.1f}" y="116" fill="#8b949e" font-family="{FONT_SANS}" font-size="12">{esc(commit_label)}</text>'
    )

    if updated_label:
        footer_parts.append(
            f'<text x="558" y="116" text-anchor="end" fill="#6e7681" font-family="{FONT_SANS}" font-size="11.5">{esc(updated_label)}</text>'
        )

    footer_svg = "\n  ".join(footer_parts)

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(repo['name'])}">
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="6" fill="#0d1117" stroke="#30363d" stroke-width="1" />

  <!-- Header: repo icon, title, Public badge -->
  <g transform="translate(22, 22) scale(0.9375)">{repo_icon}</g>
  <text x="44" y="34" fill="#58a6ff" font-family="{FONT_SANS}" font-size="15.5" font-weight="600">{esc(repo_name)}</text>

  <rect x="512" y="19" width="46" height="20" rx="10" fill="none" stroke="#30363d" stroke-width="1" />
  <text x="535" y="33" text-anchor="middle" fill="#8b949e" font-family="{FONT_SANS}" font-size="10.5" font-weight="500">Public</text>

  <!-- Description -->
  {desc_svg}

  <!-- Footer metadata -->
  {footer_svg}
</svg>
"""
    return svg


def update_readme_top_repos(top_repos: list[dict[str, Any]], username: str) -> None:
    if not README_PATH.exists():
        return
    content = README_PATH.read_text(encoding="utf-8")
    start_marker = "<!-- TOP-REPOS:START -->"
    end_marker = "<!-- TOP-REPOS:END -->"
    if start_marker not in content or end_marker not in content:
        return

    lines = [start_marker, '<p align="center">']
    for idx, repo in enumerate(top_repos, start=1):
        img_url = f"https://raw.githubusercontent.com/{username}/{username}/main/assets/repo-{idx}.svg"
        lines.append(
            f'  <a href="{esc(repo["url"])}"><img src="{img_url}" width="49%" alt="{esc(repo["name"])}" /></a>'
        )
    lines.append("</p>")
    lines.append(end_marker)
    replacement = "\n".join(lines)

    pattern = re.compile(rf"{re.escape(start_marker)}.*?{re.escape(end_marker)}", re.DOTALL)
    updated = pattern.sub(replacement, content, count=1)
    README_PATH.write_text(updated, encoding="utf-8")


def validate_svg(svg_text: str, filename: str) -> None:
    ET.fromstring(svg_text)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true", help="Generate offline preview SVGs without network")
    args = parser.parse_args()

    username = os.environ.get("GH_USERNAME") or "Nimish-Sharma-dev"
    token = os.environ.get("GITHUB_TOKEN", "")

    if args.preview or not token:
        if not args.preview:
            print("GITHUB_TOKEN not set; falling back to preview dataset.", file=sys.stderr)
        user_data = build_preview_data(username)
    else:
        user_data = fetch_github_data(username, token)

    metrics = compute_metrics(user_data)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    outputs: dict[Path, str] = {
        ASSETS_DIR / "hero-3d.svg": render_hero_svg(metrics),
        ASSETS_DIR / "progress-3d.svg": render_progress_svg(metrics),
    }
    for idx, repo in enumerate(metrics["top_repos"], start=1):
        outputs[ASSETS_DIR / f"repo-{idx}.svg"] = render_repo_card_svg(repo, idx)

    for path, svg_text in outputs.items():
        validate_svg(svg_text, path.name)
        path.write_text(svg_text, encoding="utf-8")
        print(f"Wrote {path.relative_to(ROOT_DIR)}")

    update_readme_top_repos(metrics["top_repos"], username)
    print("Updated README.md top repos block.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
