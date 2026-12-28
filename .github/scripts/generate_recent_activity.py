#!/usr/bin/env python3
"""Generate a Monochrome Noir x Editorial Telemetry SVG card for recent public GitHub activity."""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request
from xml.sax.saxutils import escape

USERNAME = os.environ.get("GITHUB_USERNAME") or os.environ.get("USERNAME_TARGET") or "Santuy06"
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
OUTPUT_PATH = pathlib.Path(os.environ.get("ACTIVITY_SVG_PATH", "assets/recent-activity.svg"))
MAX_ITEMS = 5
PROFILE_REPO = f"{USERNAME}/{USERNAME}".lower()
EXCLUDED_REPOS = {
    "repositori-kuliah/ini-namanya-anu-",
}

BOT_COMMIT_PATTERNS = (
    "chore: update 3d contribution graph",
    "chore: update recent activity",
    "generated 3d contribution",
    "[skip ci]",
)


def api_get(url: str) -> dict | list | None:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-telemetry",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"API request failed ({url}): {exc}", file=sys.stderr)
        return None


def truncate(text: str, limit: int) -> str:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)].rstrip() + "…"


def is_bot_commit(repo_name: str, message: str, actor_login: str) -> bool:
    if actor_login.lower().endswith("[bot]") or actor_login.lower() == "github-actions":
        return True
    low = message.lower()
    if repo_name.lower() == PROFILE_REPO and any(p in low for p in BOT_COMMIT_PATTERNS):
        return True
    if "[skip ci]" in low and repo_name.lower() == PROFILE_REPO:
        return True
    return False


def format_event(event: dict) -> tuple[str, str, str, str] | None:
    """Return (date_str, badge, repo_name, summary) or None if ignored."""
    ev_type = event.get("type", "")
    repo_name = (event.get("repo") or {}).get("name", "")
    actor_login = ((event.get("actor") or {}).get("login") or "").strip()
    created_raw = event.get("created_at", "")
    payload = event.get("payload") or {}

    if not repo_name or repo_name.lower() in EXCLUDED_REPOS:
        return None

    date_str = created_raw[:10] if len(created_raw) >= 10 else "----------"

    if ev_type == "PushEvent":
        ref = payload.get("ref") or ""
        branch = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else (ref or "main")
        head = (payload.get("head") or "").strip()
        short_sha = head[:7]

        commit_msg = ""
        if head:
            commit_data = api_get(f"https://api.github.com/repos/{repo_name}/commits/{head}")
            if isinstance(commit_data, dict):
                raw_msg = ((commit_data.get("commit") or {}).get("message") or "").strip()
                if raw_msg:
                    commit_msg = raw_msg.splitlines()[0].strip()

        if commit_msg:
            if is_bot_commit(repo_name, commit_msg, actor_login):
                return None
            summary = commit_msg
        else:
            if actor_login.lower().endswith("[bot]") or actor_login.lower() == "github-actions":
                return None
            summary = f"Pushed to {branch} ({short_sha})" if short_sha else f"Pushed to {branch}"

        return (date_str, "PUSH", repo_name, summary)

    if ev_type == "CreateEvent":
        ref_type = payload.get("ref_type") or "ref"
        ref = payload.get("ref") or ""
        summary = f"Created {ref_type} {ref}".strip() if ref else f"Created {ref_type}"
        return (date_str, "CREATE", repo_name, summary)

    if ev_type == "PullRequestEvent":
        action = (payload.get("action") or "updated").capitalize()
        pr = payload.get("pull_request") or {}
        number = payload.get("number") or pr.get("number") or ""
        title = pr.get("title") or "Pull request"
        summary = f"{action} #{number}: {title}" if number else f"{action}: {title}"
        return (date_str, "PR", repo_name, summary)

    if ev_type == "IssuesEvent":
        action = (payload.get("action") or "updated").capitalize()
        issue = payload.get("issue") or {}
        number = issue.get("number") or ""
        title = issue.get("title") or "Issue"
        summary = f"{action} #{number}: {title}" if number else f"{action}: {title}"
        return (date_str, "ISSUE", repo_name, summary)

    if ev_type == "WatchEvent":
        return (date_str, "STAR", repo_name, "Starred repository")

    if ev_type == "ForkEvent":
        return (date_str, "FORK", repo_name, "Forked repository")

    if ev_type == "ReleaseEvent":
        rel = payload.get("release") or {}
        tag = rel.get("tag_name") or rel.get("name") or "release"
        return (date_str, "RELEASE", repo_name, f"Published release {tag}")

    return None


def collect_activities(username: str) -> list[tuple[str, str, str, str]]:
    events = api_get(f"https://api.github.com/users/{username}/events/public?per_page=30")
    if not isinstance(events, list):
        return []

    items: list[tuple[str, str, str, str]] = []
    seen_keys: set[tuple[str, str, str]] = set()

    for ev in events:
        if len(items) >= MAX_ITEMS:
            break
        formatted = format_event(ev)
        if not formatted:
            continue
        date_str, badge, repo_name, summary = formatted
        dedup_key = (badge, repo_name.lower(), summary.lower())
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        items.append((date_str, badge, repo_name, summary))

    return items


def existing_svg_has_events(path: pathlib.Path) -> bool:
    if not path.exists():
        return False
    content = path.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r'data-event-count="(\d+)"', content)
    return bool(m and int(m.group(1)) > 0)


def render_svg(items: list[tuple[str, str, str, str]], updated_utc: str) -> str:
    section_h = 34
    header_h = 40
    row_h = 42
    bottom_pad = 14
    num_rows = max(1, len(items))
    card_h = header_h + (num_rows * row_h) + bottom_pad
    total_h = section_h + card_h
    event_count = len(items)

    rows_svg: list[str] = []
    if items:
        for idx, (date_str, badge, repo_name, summary) in enumerate(items):
            row_y = header_h + idx * row_h
            text_y = row_y + 26
            pill_y = row_y + 10

            if idx > 0:
                rows_svg.append(
                    f'    <line x1="22" y1="{row_y}" x2="1178" y2="{row_y}" stroke="#1d212a" stroke-width="1" />'
                )

            repo_display = escape(truncate(repo_name, 42))
            summary_display = escape(truncate(summary, 62))
            date_display = escape(date_str)
            badge_display = escape(badge)

            pill_stroke = "#3a404c" if badge in {"PUSH", "PR", "RELEASE"} else "#2f3642"
            pill_ink = "#f0f3f6" if badge in {"PUSH", "PR", "RELEASE"} else "#cbd5e1"

            rows_svg.append(
                f"""    <g>
      <text x="26" y="{text_y}" fill="#7a8494" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" letter-spacing="0.4">{date_display}</text>
      <rect x="124" y="{pill_y}" width="72" height="22" rx="5" fill="#181c24" stroke="{pill_stroke}" stroke-width="1" />
      <text x="160" y="{pill_y + 14.5}" text-anchor="middle" fill="{pill_ink}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" font-weight="600" letter-spacing="1">{badge_display}</text>
      <text x="214" y="{text_y}" fill="#f0f3f6" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12.5" font-weight="600">{repo_display}</text>
      <text x="578" y="{text_y}" text-anchor="middle" fill="#5c6573" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12.5">·</text>
      <text x="594" y="{text_y}" fill="#9aa4b2" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif" font-size="13.5">{summary_display}</text>
    </g>"""
            )
    else:
        row_y = header_h
        rows_svg.append(
            f"""    <g>
      <text x="600" y="{row_y + 26}" text-anchor="middle" fill="#7a8494" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" letter-spacing="1.4">NO NEW PUBLIC EVENTS IN LAST 30D · CHECK ARCHIVE BELOW</text>
    </g>"""
        )

    rows_block = "\n".join(rows_svg)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {total_h}" width="100%" data-event-count="{event_count}" role="img" aria-labelledby="act-title act-desc">
  <title id="act-title">03 // Recent Activity Log — Public GitHub Events for {escape(USERNAME)}</title>
  <desc id="act-desc">Automated monochrome editorial telemetry log of recent public GitHub activity.</desc>

  <defs>
    <clipPath id="act-clip">
      <rect x="0" y="0" width="1200" height="{card_h}" rx="12" ry="12" />
    </clipPath>
    <pattern id="act-dots" width="22" height="22" patternUnits="userSpaceOnUse">
      <circle cx="1.2" cy="1.2" r="0.8" fill="#9aa4b2" opacity="0.10" />
    </pattern>
    <linearGradient id="act-sheen" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.035" />
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0" />
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.025" />
    </linearGradient>
  </defs>

  <style>
    .act-pulse {{ animation: actPulse 3s ease-in-out infinite; }}
    @keyframes actPulse {{
      0%, 100% {{ opacity: 0.4; }}
      50% {{ opacity: 1; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .act-pulse {{ animation: none; opacity: 0.9; }}
    }}
  </style>

  <!-- Section Header: 03 // RECENT ACTIVITY LOG -->
  <g transform="translate(0, 0)">
    <rect x="0" y="9" width="6" height="6" rx="1" fill="#e6edf3" />
    <text
      x="16"
      y="16"
      fill="#9aa4b2"
      font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
      font-size="12.5"
      font-weight="600"
      letter-spacing="2"
    >03 // RECENT ACTIVITY LOG</text>
    <line x1="274" y1="12" x2="1006" y2="12" stroke="#272b33" stroke-width="1" />
    <text
      x="1200"
      y="16"
      text-anchor="end"
      fill="#5c6573"
      font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
      font-size="11"
      letter-spacing="1.4"
    >LIVE FEED · 30D WINDOW</text>
  </g>

  <!-- Activity Log Card -->
  <g transform="translate(0, {section_h})" clip-path="url(#act-clip)">
    <rect x="0" y="0" width="1200" height="{card_h}" fill="#111318" />
    <rect x="0" y="{header_h}" width="1200" height="{card_h - header_h}" fill="url(#act-dots)" />
    <rect x="0" y="0" width="1200" height="{card_h}" fill="url(#act-sheen)" />

    <!-- Telemetry Header Bar -->
    <rect x="0" y="0" width="1200" height="{header_h}" fill="#161920" />
    <line x1="0" y1="{header_h}" x2="1200" y2="{header_h}" stroke="#272b33" stroke-width="1" />
    <circle class="act-pulse" cx="30" cy="20" r="3.4" fill="#e6edf3" />
    <text
      x="44"
      y="24"
      fill="#e6edf3"
      font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
      font-size="11.5"
      font-weight="600"
      letter-spacing="1.5"
    >STREAM // PUBLIC GITHUB EVENTS</text>
    <text
      x="1172"
      y="24"
      text-anchor="end"
      fill="#7a8494"
      font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
      font-size="11"
      letter-spacing="1.1"
    >UPDATED {escape(updated_utc)}</text>

    <!-- Activity Rows -->
{rows_block}

    <!-- Outer Hairline Border & Corner Ticks -->
    <rect x="0.5" y="0.5" width="1199" height="{card_h - 1}" rx="12" ry="12" fill="none" stroke="#272b33" stroke-width="1" />
    <g stroke="#5c6573" stroke-width="1.1" fill="none" opacity="0.8">
      <path d="M12,22 L12,12 L22,12" />
      <path d="M1178,12 L1188,12 L1188,22" />
      <path d="M12,{card_h - 22} L12,{card_h - 12} L22,{card_h - 12}" />
      <path d="M1178,{card_h - 12} L1188,{card_h - 12} L1188,{card_h - 22}" />
    </g>
  </g>
</svg>
"""


def main() -> int:
    items = collect_activities(USERNAME)
    if not items and existing_svg_has_events(OUTPUT_PATH):
        print(f"No new public events in last 30d; preserving existing {OUTPUT_PATH}")
        return 0

    updated_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    svg = render_svg(items, updated_utc)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(svg, encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH} with {len(items)} event(s) [{updated_utc}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
