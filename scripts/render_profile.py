#!/usr/bin/env python3
"""Generate Jefino9488's adaptive dual-tone animated GitHub profile SVG."""
from __future__ import annotations

import argparse
import base64
import collections
import datetime as dt
import html
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
import sys
import textwrap
import urllib.error
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.github.com"

IGNORED_REPOS = frozenset({
    "jefino9488",
    "myprofileviews",
    "template-vite-react-node-postgres",
})

TECH_TICKER = (
    "PYTHON",
    "TYPESCRIPT",
    "REACT",
    "FASTAPI",
    "PYTORCH",
    "ANDROID INTERNALS",
    "LINUX",
    "DOCKER",
)

CALENDAR_QUERY = """query($login: String!) {
  user(login: $login) {
    login
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            contributionLevel
            weekday
          }
        }
      }
    }
  }
}"""

LEVELS = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}

# Deterministic subtle starfield coordinates inside the hero backdrop
STARS = (
    (64, 78, 0.9, 0.30), (118, 126, 0.7, 0.22), (186, 84, 1.0, 0.28),
    (242, 162, 0.8, 0.18), (314, 92, 0.7, 0.24), (376, 138, 1.1, 0.26),
    (438, 76, 0.8, 0.20), (492, 198, 0.9, 0.22), (512, 114, 0.7, 0.18),
    (82, 238, 0.8, 0.22), (168, 286, 0.9, 0.25), (292, 268, 0.7, 0.18),
    (418, 294, 1.0, 0.24), (478, 256, 0.8, 0.20), (836, 98, 0.9, 0.26),
    (812, 304, 0.8, 0.22), (566, 306, 0.7, 0.18), (694, 62, 0.9, 0.24),
)

DARK_VARS = {
    "bg": "#0c1310",
    "tile": "#101915",
    "tile-hi": "#16211c",
    "elevated": "#182420",
    "inset": "#080f0c",
    "line": "#1d2a24",
    "line-strong": "#2e4038",
    "ink": "#e9ede7",
    "muted": "#93a39a",
    "faint": "#5f6f66",
    "accent": "#e2572b",
    "accent-ink": "#ea6d44",
    "success": "#35d07f",
    "warm": "#d89b45",
    "ghost": "rgba(233,237,231,0.045)",
    "glow-op": "0.13",
    "sheen-op": "0.04",
    "flip-sheen-op": "0.35",
    "star": "#93a39a",
    "flip-bg": "#c9d1c3",
    "flip-tile": "#d4dbcf",
    "flip-elevated": "#bfc9ba",
    "flip-line": "#a8b3a2",
    "flip-line-strong": "#8d998a",
    "flip-ink": "#161d18",
    "flip-muted": "#4c594f",
    "flip-faint": "#6b776c",
    "level0": "#b3beae",
    "level1": "#cfa18b",
    "level2": "#d78464",
    "level3": "#dd6c44",
    "level4": "#e2572b",
}

LIGHT_VARS = {
    "bg": "#c9d1c3",
    "tile": "#d4dbcf",
    "tile-hi": "#dde3d9",
    "elevated": "#bfc9ba",
    "inset": "#b3beae",
    "line": "#a8b3a2",
    "line-strong": "#8d998a",
    "ink": "#161d18",
    "muted": "#4c594f",
    "faint": "#6b776c",
    "accent": "#e2572b",
    "accent-ink": "#b83d18",
    "success": "#1b9657",
    "warm": "#a86b18",
    "ghost": "rgba(22,29,24,0.055)",
    "glow-op": "0.09",
    "sheen-op": "0.35",
    "flip-sheen-op": "0.04",
    "star": "#4c594f",
    "flip-bg": "#0c1310",
    "flip-tile": "#101915",
    "flip-elevated": "#182420",
    "flip-line": "#1d2a24",
    "flip-line-strong": "#2e4038",
    "flip-ink": "#e9ede7",
    "flip-muted": "#93a39a",
    "flip-faint": "#5f6f66",
    "level0": "#1d2a24",
    "level1": "#562a1d",
    "level2": "#883921",
    "level3": "#b84926",
    "level4": "#e2572b",
}


def error_label(exc: BaseException) -> str:
    """Return status code or exception type without leaking tokens or payloads."""
    return f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__


def github_request(path: str, token: str | None, data: dict | None = None):
    """Issue a GitHub REST or GraphQL API request."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "jefino-profile-telemetry",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    body = None if data is None else json.dumps(data).encode("utf-8")
    req = urllib.request.Request(API + path, headers=headers, data=body)
    with urllib.request.urlopen(req, timeout=35) as res:
        return json.load(res), res.headers


def is_public_repo(repo: dict) -> bool:
    """Return True only when a repository is strictly public."""
    return repo.get("private") is False and repo.get("visibility", "public") == "public"


def fetch_repos(login: str, token: str | None):
    """Fetch public profile metadata and all owned public repositories."""
    encoded = urllib.parse.quote(login, safe="")
    user, _ = github_request(f"/users/{encoded}", token)
    repos = []
    page = 1
    while True:
        result, headers = github_request(
            f"/users/{encoded}/repos?type=owner&per_page=100&page={page}",
            token,
        )
        if not isinstance(result, list):
            raise ValueError("Expected a list of public repositories")
        repos.extend(
            r for r in result
            if is_public_repo(r)
            and (r.get("owner") or {}).get("login", "").casefold() == login.casefold()
        )
        if 'rel="next"' not in headers.get("Link", ""):
            break
        page += 1
    return user, repos


def fetch_pull_requests_count(login: str, token: str | None) -> int | None:
    """Fetch total count of public authored pull requests."""
    query = urllib.parse.urlencode({"q": f"author:{login} type:pr is:public", "per_page": 1})
    raw, _ = github_request(f"/search/issues?{query}", token)
    count = raw.get("total_count")
    if isinstance(count, int) and count >= 0:
        return count
    return None


def active_projects(repos: list[dict] | None, login: str) -> list[dict] | None:
    """Filter to owned non-fork public repositories, excluding meta/profile repos."""
    if repos is None:
        return None
    ignored = set(IGNORED_REPOS) | {login.casefold()}
    return [
        r for r in repos
        if not r.get("fork")
        and is_public_repo(r)
        and r.get("name", "").casefold() not in ignored
    ]


def checked_count(n) -> int:
    """Validate contribution counts are non-negative integers."""
    if type(n) is not int or n < 0:
        raise ValueError("Invalid contribution count")
    return n


def normalize_calendar(days: list[dict], total: int | None = None) -> dict:
    """Validate and group rolling 365-day contribution data into Sunday-start weeks."""
    by_date = {}
    for d in days:
        date = dt.date.fromisoformat(d["date"])
        n = checked_count(d["contributionCount"])
        level = d.get("level")
        if level is not None and (type(level) is not int or not 0 <= level <= 4):
            raise ValueError("Invalid contribution level")
        if date in by_date:
            raise ValueError("Duplicate calendar date")
        by_date[date] = {
            "date": date.isoformat(),
            "contributionCount": n,
            "weekday": (date.weekday() + 1) % 7,
            "level": level,
        }
    dates = sorted(by_date)
    today = dt.datetime.now(dt.timezone.utc).date()
    if not 364 <= len(dates) <= 367 or abs((dates[-1] - today).days) > 1:
        raise ValueError("Incomplete or stale last-year calendar")
    if (dates[-1] - dates[0]).days + 1 != len(dates):
        raise ValueError("Calendar contains missing days")
    summed = sum(d["contributionCount"] for d in by_date.values())
    if total is not None and checked_count(total) != summed:
        raise ValueError("Calendar total does not match daily counts")
    weeks = []
    for date in dates:
        day = by_date[date]
        if not weeks or day["weekday"] == 0:
            weeks.append({"contributionDays": []})
        weeks[-1]["contributionDays"].append(day)
    if len(weeks) > 54:
        raise ValueError("Calendar exceeds renderer width")
    return {"totalContributions": summed, "weeks": weeks}


def fetch_graphql_calendar(login: str, token: str | None, require_owner: bool = False) -> dict:
    """Fetch aggregate contribution calendar via GitHub GraphQL API."""
    if not token:
        raise ValueError("Missing calendar token")
    query = CALENDAR_QUERY
    if require_owner:
        query = query.replace("user(login: $login)", "viewer { login } user(login: $login)", 1)
    data, _ = github_request("/graphql", token, {"query": query, "variables": {"login": login}})
    if data.get("errors"):
        raise ValueError("GraphQL calendar rejected")
    payload = data["data"]
    if require_owner and payload["viewer"]["login"].casefold() != login.casefold():
        raise ValueError("Calendar PAT does not belong to the profile owner")
    user = payload["user"]
    if user["login"].casefold() != login.casefold():
        raise ValueError("Unexpected calendar user")
    raw = user["contributionsCollection"]["contributionCalendar"]
    days = [
        {
            "date": d["date"],
            "contributionCount": d["contributionCount"],
            "level": LEVELS[d["contributionLevel"]],
        }
        for w in raw["weeks"]
        for d in w["contributionDays"]
    ]
    return normalize_calendar(days, raw["totalContributions"])


class ContributionHTML(HTMLParser):
    """Extract only aggregate daily dates, counts, and intensity levels."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cells = []
        self.tips = {}
        self.tip_id = None
        self.tip_text = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("td", "rect") and a.get("data-date") and a.get("data-level") is not None:
            self.cells.append({
                k: a.get(k)
                for k in ("data-date", "data-level", "data-count", "id", "aria-label", "title")
            })
        if tag == "tool-tip" and a.get("for"):
            self.tip_id = a["for"]
            self.tip_text = []

    def handle_data(self, data):
        if self.tip_id is not None:
            self.tip_text.append(data)

    def handle_endtag(self, tag):
        if tag == "tool-tip" and self.tip_id is not None:
            self.tips[self.tip_id] = " ".join(self.tip_text)
            self.tip_id = None
            self.tip_text = []


def parse_public_calendar(document: str) -> dict:
    """Parse anonymized contribution grid HTML from GitHub profile fragment."""
    parser = ContributionHTML()
    parser.feed(document)
    parser.close()
    days = []
    for a in parser.cells:
        n = a["data-count"]
        if n is not None and re.fullmatch(r"\d+", n):
            count = int(n)
        else:
            label = " ".join(filter(None, (a["aria-label"], a["title"], parser.tips.get(a["id"]))))
            m = re.search(r"(?<![\w,])([0-9][0-9,]*|No)\s+contributions?\b", label, re.I)
            if not m:
                raise ValueError("Public calendar missing exact daily count")
            count = 0 if m[1].lower() == "no" else int(m[1].replace(",", ""))
        days.append({
            "date": a["data-date"],
            "contributionCount": count,
            "level": int(a["data-level"]),
        })
    return normalize_calendar(days)


def fetch_public_calendar(login: str) -> dict:
    """Fetch anonymized public contributions grid HTML."""
    url = f"https://github.com/users/{urllib.parse.quote(login, safe='')}/contributions"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "jefino-profile-telemetry",
            "Accept": "text/html",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=35) as response:
        document = response.read(4_000_001)
    if len(document) > 4_000_000:
        raise ValueError("Unexpected calendar response size")
    return parse_public_calendar(document.decode("utf-8"))


def calendar_dates(cal: dict) -> tuple[str, ...]:
    """Return ordered date keys from a normalized calendar."""
    return tuple(d["date"] for w in cal["weeks"] for d in w["contributionDays"])


def fetch_calendar(login: str, personal_token: str | None, action_token: str | None = None) -> dict:
    """Compare complete calendar snapshots and pick highest verified count for identical date window."""
    sources = [("public profile", lambda: fetch_public_calendar(login))]
    if action_token:
        sources.append(("GH_TOKEN GraphQL", lambda: fetch_graphql_calendar(login, action_token)))
    if personal_token and personal_token != action_token:
        sources.append((
            "personal GraphQL",
            lambda: fetch_graphql_calendar(login, personal_token, require_owner=True),
        ))
    valid = []
    for name, fetcher in sources:
        try:
            cal = fetcher()
            valid.append((name, cal))
            print(f'Calendar [{name}]: {cal["totalContributions"]:,} contributions', file=sys.stderr)
        except (urllib.error.URLError, ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
            print(f"Calendar [{name}] unavailable ({error_label(exc)})", file=sys.stderr)
    if not valid:
        raise ValueError("No complete contribution calendar available")
    baseline = next((item for item in valid if item[0] == "public profile"), None)
    if baseline is None:
        baseline = max(valid, key=lambda item: calendar_dates(item[1])[-1])
    comparable = [item for item in valid if calendar_dates(item[1]) == calendar_dates(baseline[1])]
    if len(comparable) != len(valid):
        print("Calendar windows differ; comparing identical dates only.", file=sys.stderr)
    name, selected = max(comparable, key=lambda item: item[1]["totalContributions"])
    print(f'Calendar selected: {name} ({selected["totalContributions"]:,})', file=sys.stderr)
    return selected


def timestamp(value: str) -> dt.datetime:
    """Parse ISO-8601 UTC timestamp."""
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def fetch_commit_history(login: str, token: str | None, now: dt.datetime | None = None) -> list[dict]:
    """Search indexed public default-branch commits authored by login in the last 90 days."""
    now = now or dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(days=90)
    qualifier = f"author:{login} is:public author-date:>={since.date().isoformat()}"
    found = []
    seen = set()
    for page in range(1, 11):
        query = urllib.parse.urlencode({
            "q": qualifier,
            "sort": "author-date",
            "order": "desc",
            "per_page": 100,
            "page": page,
        })
        raw, headers = github_request(f"/search/commits?{query}", token)
        if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
            raise ValueError("Expected GitHub commit search results")
        if raw.get("incomplete_results"):
            raise ValueError("GitHub commit search returned incomplete results")
        for item in raw["items"]:
            if (item.get("author") or {}).get("login", "").casefold() != login.casefold():
                continue
            repo = item.get("repository") or {}
            full = repo.get("full_name", "")
            if not is_public_repo(repo) or not full or "/" not in full:
                continue
            if full.casefold() == f"{login}/{login}".casefold():
                continue
            date = item["commit"]["author"]["date"]
            if not since <= timestamp(date) <= now:
                continue
            key = (full.casefold(), item["sha"])
            if key in seen:
                continue
            seen.add(key)
            found.append({
                "repo": full,
                "sha": item["sha"],
                "date": date,
                "message": item["commit"]["message"],
                "language": repo.get("language"),
            })
        if len({c["repo"].casefold() for c in found}) >= 5 and len({c["sha"] for c in found}) >= 7:
            break
        if 'rel="next"' not in headers.get("Link", ""):
            break
    return sorted(found, key=lambda c: (timestamp(c["date"]), c["repo"], c["sha"]), reverse=True)


def clean_text(value: str) -> str:
    """Strip invalid XML control characters and surrogates."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value or ""))


def short(value: str, limit: int = 24) -> str:
    """Collapse whitespace and truncate with an ellipsis when needed."""
    cleaned = " ".join(clean_text(value).split())
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1] + "…"


def fmt(n) -> str:
    """Format large counters cleanly."""
    if not isinstance(n, int):
        return str(n)
    return f"{n:,}" if n < 100_000 else f"{n / 1000:.1f}k"


def norm_lang(lang: str | None) -> str:
    """Normalize language names to match portfolio presentation."""
    if not lang:
        return "Code"
    return "Batch" if lang == "Batchfile" else lang


def text(x, y, s, cls="mono muted", size=12, anchor="start", extra="") -> str:
    """Render an escaped SVG <text> element."""
    safe = escape(clean_text(s))
    extra_attr = f" {extra}" if extra else ""
    return f'<text x="{x}" y="{y}" class="{cls}" font-size="{size}" text-anchor="{anchor}"{extra_attr}>{safe}</text>'


def wire(d: str) -> str:
    """Render a structural hairline trace paired with an animated ember flow trace."""
    return f'<path class="wire" d="{d}"/><path class="flow" d="{d}"/>'


def pulse_dot(x, y, delay: float = 0.0, fill: str = "var(--accent)", r: float = 3.8) -> str:
    """Render an animated pulsing signal dot."""
    return f'<circle cx="{x}" cy="{y}" r="{r}" class="pulse" style="animation-delay:{delay:.2f}s" fill="{fill}"/>'


def corner_ticks(x: float, y: float, w: float, h: float, pad: float = 8, arm: float = 11) -> str:
    """Render technical ember corner registration brackets (Home.tsx portrait motif)."""
    x1, y1 = x - pad, y - pad
    x2, y2 = x + w + pad, y + h + pad
    paths = [
        f"M{x1} {y1 + arm}V{y1}H{x1 + arm}",
        f"M{x2 - arm} {y1}H{x2}V{y1 + arm}",
        f"M{x1} {y2 - arm}V{y2}H{x1 + arm}",
        f"M{x2 - arm} {y2}H{x2}V{y2 - arm}",
    ]
    return "".join(
        f'<path d="{d}" fill="none" stroke="var(--accent)" stroke-width="1.6" stroke-linecap="round"/>'
        for d in paths
    )


def bento_card(
    x: float,
    y: float,
    w: float,
    h: float,
    rx: int = 16,
    fill: str = "var(--tile)",
    stroke: str = "var(--line)",
    sheen_id: str = "tile-sheen",
) -> str:
    """Render a soft matte bento tile with top-edge highlight sheen."""
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}"/>'
        f'<rect x="{x + 0.5}" y="{y + 0.5}" width="{w - 1}" height="{h - 1}" rx="{max(1, rx - 1)}" fill="url(#{sheen_id})" stroke="none"/>'
    )


def kicker(y: float, index: str, label: str, light_flip: bool = False) -> str:
    """Render Jefino's bracketed editorial kicker and gradient hairline divider."""
    cls = "mono flip-faint" if light_flip else "mono faint"
    line_url = "url(#flip-rule-grad)" if light_flip else "url(#rule-grad)"
    return (
        f'<text x="32" y="{y}" class="{cls}" font-size="10.5" letter-spacing="2.2">'
        f'( {escape(index)} <tspan fill="var(--accent)">·</tspan> {escape(label.upper())} )</text>'
        f'<rect x="32" y="{y + 12}" width="816" height="1" fill="{line_url}"/>'
    )


def format_stamp(date: str) -> str:
    """Format timestamp as DD Mon HH:MM UTC."""
    return timestamp(date).astimezone(dt.timezone.utc).strftime("%d %b %H:%M UTC")


def summary(message: str | None, limit: int = 66) -> str:
    """Extract first line of commit message and truncate cleanly."""
    lines = (message or "").splitlines()
    first = lines[0] if lines else "Untitled commit"
    return short(first or "Untitled commit", limit)


def build_font_css(embed_fonts: bool) -> str:
    """Inline self-hosted Poppins/Inter WOFF2 fonts if available and enabled."""
    if not embed_fonts:
        return ""
    rules = []
    font_specs = [
        ("Poppins", 600, ROOT / "public/fonts/poppins-600.woff2"),
        ("Poppins", 400, ROOT / "public/fonts/poppins-400.woff2"),
        ("Inter", 600, ROOT / "public/fonts/inter-600.woff2"),
    ]
    for family, weight, path in font_specs:
        if path.is_file():
            b64 = base64.b64encode(path.read_bytes()).decode("ascii")
            rules.append(
                f"@font-face{{font-family:'{family}';font-style:normal;font-weight:{weight};"
                f"src:url('data:font/woff2;base64,{b64}') format('woff2')}}"
            )
    return "".join(rules)


def var_block(mapping: dict[str, str]) -> str:
    """Serialize CSS custom properties."""
    return ";".join(f"--{k}:{v}" for k, v in mapping.items())


def render_hero(user: dict | None, login: str) -> tuple[str, int]:
    """Render Section 00 — Concrete-poetry Hero Manifesto, corner-tick loop & tech strip."""
    user = user or {}
    loc = short(user.get("location") or "Chennai, IN", 24)
    company = short(user.get("company") or "@AxionAOSP @FrameworksForge", 34)
    eyebrow = f"@{login}  ·  {loc}  ·  {company}"

    parts = [
        '<g id="section-hero" role="group" aria-label="Hero manifesto">',
        '<desc>Jefino9488 editorial manifesto, engineering loop, and core technology strip.</desc>',
        '<circle cx="670" cy="182" r="240" fill="url(#ember-glow)"/>',
    ]
    for sx, sy, sr, sop in STARS:
        parts.append(f'<circle cx="{sx}" cy="{sy}" r="{sr}" fill="var(--star)" opacity="{sop}"/>')

    # Ghost backdrop typography scoped cleanly behind the left manifesto column
    parts.append('<text x="242" y="182" class="display ghost" font-size="72" text-anchor="middle" letter-spacing="-2.6">SOFTWARE</text>')
    parts.append('<text x="242" y="252" class="display ghost" font-size="72" text-anchor="middle" letter-spacing="-2.6">TOOLS</text>')

    # Left column: eyebrow + concrete-poetry display headline + animated ember underline + bio
    parts.append(text(34, 84, eyebrow, "mono muted", 10.5, extra='letter-spacing="0.8"'))
    parts.append('<text x="32" y="138" class="display ink" font-size="43" letter-spacing="-1.6">I build software,</text>')
    parts.append('<text x="68" y="185" class="display ink" font-size="43" letter-spacing="-1.6">automation &amp;</text>')
    parts.append(
        '<text x="32" y="232" class="display muted" font-size="43" letter-spacing="-1.6">'
        'tools<tspan fill="var(--accent)">.</tspan></text>'
    )
    parts.append('<path d="M34 246Q94 241 155 246" stroke="var(--accent)" stroke-width="1.8" fill="none" opacity="0.65"/>')
    parts.append('<path class="flow" d="M34 246Q94 241 155 246"/>')

    bio_lines = textwrap.wrap(
        " ".join((user.get("bio") or "Full-stack developer focused on AI agents, Android systems tooling, and open-source software.").split()),
        width=54,
        max_lines=2,
        placeholder="…",
    )
    for idx, line in enumerate(bio_lines):
        parts.append(text(34, 275 + idx * 19, line, "sans muted", 12.5))

    # Right column: offset frame + ember corner ticks + 3-node loop bento card
    parts.append('<rect x="544" y="64" width="302" height="222" rx="18" fill="none" stroke="var(--line-strong)"/>')
    parts.append(corner_ticks(532, 74, 304, 218, pad=7, arm=11))
    parts.append(bento_card(532, 74, 304, 218, rx=16))
    parts.append('<rect x="546" y="88" width="276" height="190" rx="11" fill="url(#grid)" stroke="var(--line)"/>')
    parts.append('<circle cx="563" cy="106" r="3.5" class="live-dot" fill="var(--success)"/>')
    parts.append(text(574, 109.5, "ENGINEERING LOOP · LIVE", "mono muted", 9.5, extra='letter-spacing="1.4"'))

    # Loop wires & nodes inside focal panel
    parts.append(wire("M674 146H696"))
    parts.append(wire("M752 165V200H684V212"))
    parts.append(wire("M622 232H606V165"))
    parts.append(pulse_dot(685, 146, 0.0))
    parts.append(pulse_dot(752, 187, -1.1))
    parts.append(pulse_dot(606, 198, -2.2))

    for nx, ny, nw, nlabel in (
        (560, 127, 114, "SYSTEMS"),
        (696, 127, 112, "AI AGENTS"),
        (622, 212, 124, "FULL-STACK"),
    ):
        parts.append(f'<rect x="{nx}" y="{ny}" width="{nw}" height="38" rx="8" fill="var(--inset)" stroke="var(--line-strong)"/>')
        parts.append(text(nx + nw / 2, ny + 23, nlabel, "mono ink", 10.5, "middle", 'letter-spacing="1.1"'))

    # Tech ticker strip — proportional spacing by label width so longer items never collide
    parts.append('<path d="M32 318H848" stroke="var(--line)"/>')
    parts.append('<path d="M32 352H848" stroke="var(--line)"/>')
    char_px = 7.1
    widths = [len(item) * char_px for item in TECH_TICKER]
    gap = (812.0 - sum(widths)) / max(1, len(TECH_TICKER) - 1)
    cursor = 34.0
    for i, (item, w) in enumerate(zip(TECH_TICKER, widths)):
        cx = cursor + w / 2.0
        parts.append(text(cx, 339, item, "mono faint", 9.5, "middle", 'letter-spacing="1.3"'))
        if i < len(TECH_TICKER) - 1:
            dot_x = cursor + w + gap / 2.0
            parts.append(f'<circle cx="{dot_x:.1f}" cy="335.5" r="1.8" fill="var(--accent)" opacity="0.75"/>')
        cursor += w + gap

    parts.append("</g>")
    return "".join(parts), 374


def render_telemetry(user: dict | None, repos: list[dict] | None, pr_count: int | None, login: str, y0: int) -> tuple[str, int]:
    """Render Section 01 — Live Telemetry Bento circuit."""
    known = user is not None and repos is not None
    vals = [
        fmt(len(repos)) if known else "—",
        fmt(sum(r["stargazers_count"] for r in repos)) if known else "—",
        fmt(sum(r["forks_count"] for r in repos)) if known else "—",
        fmt(user["followers"]) if known else "—",
    ]
    pr_label = f"PUBLIC PRs: {fmt(pr_count)}" if pr_count is not None else "OPEN SOURCE TELEMETRY"

    by = y0 + 44
    parts = [
        f'<g id="section-01" role="group" aria-label="Live telemetry">',
        f'<desc>Public repositories, stars, forks, followers and authored PRs: {", ".join(vals)}.</desc>',
        kicker(y0 + 18, "01", "Live telemetry & workbench"),
        bento_card(32, by, 816, 212, rx=18),
        f'<rect x="33" y="{by + 1}" width="814" height="210" rx="17" fill="url(#grid)"/>',
    ]

    # Orthogonal animated traces from 4 metric nodes to central profile hub
    for d in (
        f"M254 {by + 58}H296V{by + 106}H326",
        f"M254 {by + 154}H296V{by + 106}",
        f"M554 {by + 106}H584V{by + 58}H626",
        f"M584 {by + 106}V{by + 154}H626",
    ):
        parts.append(wire(d))

    # Central hub card
    parts.append(f'<rect x="326" y="{by + 54}" width="228" height="104" rx="14" fill="var(--bg)" stroke="var(--accent)"/>')
    parts.append(f'<circle cx="348" cy="{by + 77}" r="3.5" class="live-dot" fill="var(--success)"/>')
    parts.append(text(359, by + 80.5, "PUBLIC PROFILE", "mono faint", 9.5, extra='letter-spacing="1.4"'))
    parts.append(text(440, by + 114, f"@{login}", "display ink", 22, "middle", 'letter-spacing="-0.6"'))
    parts.append(text(440, by + 139, pr_label, "mono accent-ink", 10, "middle", 'letter-spacing="1.1"'))
    parts.append(pulse_dot(326, by + 106, 0.0))
    parts.append(pulse_dot(554, by + 106, -1.4))

    cards = [
        (48, by + 22, "PUBLIC REPOS", vals[0], "var(--accent)", 0.0),
        (48, by + 118, "STARS RECEIVED", vals[1], "var(--warm)", -0.7),
        (626, by + 22, "FORKS RECEIVED", vals[2], "var(--accent)", -1.4),
        (626, by + 118, "FOLLOWERS", vals[3], "var(--success)", -2.1),
    ]
    for cx, cy, label, value, dot_fill, delay in cards:
        parts.append(f'<rect x="{cx}" y="{cy}" width="206" height="72" rx="12" fill="var(--inset)" stroke="var(--line-strong)"/>')
        parts.append(text(cx + 16, cy + 23, label, "mono faint", 9.5, extra='letter-spacing="1.4"'))
        parts.append(text(cx + 16, cy + 56, value, "display ink", 27, extra='letter-spacing="-0.8"'))
        parts.append(pulse_dot(cx + 188, cy + 20, delay, dot_fill, 3.4))

    note = (
        "All owned public repositories, aggregate stars/forks, followers, and public authored pull requests."
        if known
        else "Awaiting first successful GitHub API refresh; live metrics will populate automatically."
    )
    parts.append(text(34, by + 232, note, "mono faint", 9.8))
    parts.append("</g>")
    return "".join(parts), by + 258


def render_atlas(projects: list[dict] | None, y0: int) -> tuple[str, int]:
    """Render Section 02 — Repository Atlas (Top 5 Starred + Language Share)."""
    ranked = sorted(
        (r for r in (projects or []) if r.get("stargazers_count", 0) > 0),
        key=lambda r: (-r["stargazers_count"], -r.get("forks_count", 0), r["name"].casefold()),
    )[:5]
    langs = collections.Counter(norm_lang(r.get("language")) for r in (projects or []) if r.get("language"))
    top_langs = sorted(langs.items(), key=lambda pair: (-pair[1], pair[0]))[:5]
    total_langs = sum(langs.values())

    by = y0 + 44
    parts = [
        '<g id="section-02" role="group" aria-label="Repository atlas">',
        '<desc>Top active public repositories by stars and primary language distribution.</desc>',
        kicker(y0 + 18, "02", "Repository atlas"),
        bento_card(32, by, 438, 266, rx=18),
        bento_card(484, by, 364, 266, rx=18),
        text(50, by + 26, "SELECTED WORK / BY STARS", "mono faint", 9.8, extra='letter-spacing="1.5"'),
        text(502, by + 26, "PRIMARY LANGUAGES / BY REPO COUNT", "mono faint", 9.8, extra='letter-spacing="1.5"'),
    ]

    if not ranked:
        msg = "Awaiting repository data" if projects is None else "No starred public repositories"
        parts.append(text(251, by + 144, msg, "mono muted", 11, "middle"))
    else:
        for i, repo in enumerate(ranked):
            ry = by + 42 + i * 42
            idx_num = f"{i + 1:02d}"
            parts.append(f'<rect x="48" y="{ry}" width="406" height="35" rx="9" fill="var(--inset)" stroke="var(--line)"/>')
            parts.append(
                f'<text x="61" y="{ry + 22.5}" class="display" font-size="14" '
                f'fill="none" stroke="var(--line-strong)" stroke-width="1.1">{idx_num}</text>'
            )
            parts.append(text(88, ry + 21.5, short(repo["name"], 22), "mono ink", 11.5))
            lang_label = norm_lang(repo.get("language"))
            parts.append(text(378, ry + 21, short(lang_label, 12), "mono faint", 9.5, "end"))
            parts.append(text(442, ry + 21.5, f'{fmt(repo["stargazers_count"])} ★', "mono warm", 11, "end"))

    if not top_langs:
        msg = "Awaiting language data" if projects is None else "No primary languages detected"
        parts.append(text(666, by + 144, msg, "mono muted", 11, "middle"))
    else:
        for i, (lang, count) in enumerate(top_langs):
            ly = by + 56 + i * 41
            pct = 100.0 * count / max(1, total_langs)
            fill_w = max(4.0, round(328.0 * count / max(1, total_langs), 1))
            parts.append(text(502, ly, short(lang, 22), "mono ink", 11.5))
            parts.append(text(830, ly, f"{pct:.1f}%", "mono muted", 11, "end"))
            parts.append(f'<rect x="502" y="{ly + 9}" width="328" height="7" rx="3.5" fill="var(--elevated)"/>')
            parts.append(f'<rect x="502" y="{ly + 9}" width="{fill_w}" height="7" rx="3.5" fill="var(--accent)"/>')
            parts.append(f'<path class="barflow" d="M502 {ly + 12.5}h{fill_w}"/>')

    parts.append(
        text(
            34,
            by + 286,
            "Owned non-fork public repositories (excluding meta repos). Language share by repository count.",
            "mono faint",
            9.8,
        )
    )
    parts.append("</g>")
    return "".join(parts), by + 312


def recent_projects(commits: list[dict], login: str = "") -> list[dict]:
    """Return up to 5 distinct repositories ordered by newest authored commit, deduplicating mirrored SHAs."""
    seen_repos = set()
    seen_shas = set()
    rows = []
    ordered = sorted(
        commits,
        key=lambda x: (
            timestamp(x["date"]),
            1 if login and x["repo"].casefold().startswith(f"{login.casefold()}/") else 0,
            x["repo"],
            x["sha"],
        ),
        reverse=True,
    )
    for c in ordered:
        key = c["repo"].casefold()
        if key in seen_repos or c["sha"] in seen_shas:
            continue
        seen_repos.add(key)
        seen_shas.add(c["sha"])
        rows.append(c)
    return rows[:5]


def recent_commits(commits: list[dict]) -> list[dict]:
    """Return up to 7 unique recent commits."""
    seen = set()
    rows = []
    for c in sorted(commits, key=lambda x: (timestamp(x["date"]), x["repo"], x["sha"]), reverse=True):
        if c["sha"] not in seen:
            seen.add(c["sha"])
            rows.append(c)
    return rows[:7]


def render_work_in_motion(commits: list[dict] | None, login: str, y0: int) -> tuple[str, int]:
    """Render Section 03 — Work in Motion (5 active projects by latest commit)."""
    rows = recent_projects(commits or [], login)
    by = y0 + 44
    parts = [
        '<g id="section-03" role="group" aria-label="Work in motion">',
        '<desc>Up to five public repositories ranked by latest authored commit.</desc>',
        kicker(y0 + 18, "03", "Work in motion"),
        bento_card(32, by, 816, 294, rx=18),
        f'<rect x="33" y="{by + 1}" width="814" height="292" rx="17" fill="url(#grid)"/>',
    ]

    if not rows:
        msg = "Awaiting commit telemetry" if commits is None else "No matching public commits in the last 90 days"
        parts.append(text(440, by + 150, msg, "mono muted", 12, "middle"))
    else:
        hub_y = by + 110
        parts.append(f'<rect x="50" y="{hub_y}" width="144" height="74" rx="12" fill="var(--bg)" stroke="var(--accent)"/>')
        parts.append(text(122, hub_y + 24, "90-DAY PULSE", "mono faint", 9.2, "middle", 'letter-spacing="1.4"'))
        parts.append(text(122, hub_y + 47, short(login, 13), "display ink", 17, "middle", 'letter-spacing="-0.4"'))
        parts.append(text(122, hub_y + 62, "AUTHORED", "mono accent-ink", 9.0, "middle", 'letter-spacing="1.3"'))
        for i, row in enumerate(rows):
            ry = by + 16 + i * 54
            parts.append(wire(f"M194 {hub_y + 37}H226V{ry + 22}H262"))
            parts.append(pulse_dot(242, ry + 22, -i * 0.65))
            parts.append(f'<rect x="262" y="{ry}" width="568" height="44" rx="10" fill="var(--inset)" stroke="var(--line)"/>')
            parts.append(text(277, ry + 17, short(row["repo"], 45), "mono ink", 11.5))
            parts.append(text(815, ry + 17, format_stamp(row["date"]), "mono accent-ink", 10.5, "end"))
            parts.append(text(277, ry + 34, summary(row["message"], 64), "mono muted", 10))

    parts.append(
        text(
            34,
            by + 314,
            "Public repositories across owners / indexed default-branch commits / 90 days / UTC.",
            "mono faint",
            9.8,
        )
    )
    parts.append("</g>")
    return "".join(parts), by + 340


def render_commit_journal(commits: list[dict] | None, y0: int) -> tuple[str, int]:
    """Render Section 04 — Commit Journal in Jefino's hairline-divided ledger style."""
    rows = recent_commits(commits or [])
    by = y0 + 44
    parts = [
        '<g id="section-04" role="group" aria-label="Commit journal">',
        '<desc>Up to seven recent public commits authored by the profile owner.</desc>',
        kicker(y0 + 18, "04", "Commit journal"),
        bento_card(32, by, 816, 336, rx=18),
    ]

    if not rows:
        msg = "Awaiting commit telemetry" if commits is None else "No matching public commits in the last 90 days"
        parts.append(text(440, by + 172, msg, "mono muted", 12, "middle"))
    else:
        parts.append(wire(f"M62 {by + 31}V{by + 31 + (len(rows) - 1) * 44}"))
        for i, row in enumerate(rows):
            ry = by + 31 + i * 44
            parts.append(pulse_dot(62, ry, -i * 0.45))
            parts.append(text(84, ry - 1, short(row["repo"], 54), "mono accent-ink", 11))
            parts.append(text(828, ry - 1, f'{format_stamp(row["date"])}  /  {row["sha"][:7]}', "mono faint", 10, "end"))
            parts.append(text(84, ry + 16, summary(row["message"], 86), "mono ink", 11.5))
            if i < len(rows) - 1:
                parts.append(f'<path d="M84 {ry + 24}H828" stroke="var(--line)" stroke-dasharray="2 5"/>')

    parts.append(
        text(
            34,
            by + 356,
            "Latest indexed public default-branch commits / author timestamps / unique SHAs / UTC.",
            "mono faint",
            9.8,
        )
    )
    parts.append("</g>")
    return "".join(parts), by + 388


def render_activity_body(cal: dict | None, login: str, tile_y: int) -> str:
    """Render the inner contribution calendar SVG block (retained on transient API failures)."""
    parts = [
        bento_card(
            32,
            tile_y,
            816,
            224,
            rx=18,
            fill="var(--flip-tile)",
            stroke="var(--flip-line)",
            sheen_id="flip-tile-sheen",
        ),
    ]
    if not cal:
        parts.append(text(440, tile_y + 104, "Awaiting contribution calendar", "display flip-ink", 20, "middle"))
        parts.append(text(440, tile_y + 130, "The scheduled workflow will populate the 365-day activity grid.", "mono flip-muted", 11, "middle"))
        return "".join(parts)

    parts.append(text(52, tile_y + 28, "ROLLING 365 DAYS", "mono flip-faint", 10, extra='letter-spacing="1.6"'))
    parts.append(
        f'<text x="828" y="{tile_y + 28}" class="mono flip-muted" font-size="11.5" text-anchor="end">'
        f'<tspan class="display flip-ink" font-size="15">{escape(fmt(cal["totalContributions"]))}</tspan> contributions</text>'
    )

    weeks = cal["weeks"]
    days = [d for w in weeks for d in w["contributionDays"]]
    maxcount = max((d["contributionCount"] for d in days), default=0)
    step = 14
    grid_w = len(weeks) * step - 3
    x0 = 450 - grid_w // 2
    y0 = tile_y + 62
    last_month = None
    last_label = -10

    for i, week in enumerate(weeks):
        for d in week["contributionDays"]:
            date = dt.date.fromisoformat(d["date"])
            n = d["contributionCount"]
            level = d.get("level")
            if level is None:
                level = 0 if n == 0 else min(4, 1 + int(3 * math.sqrt(n / max(1, maxcount))))
            x = x0 + i * step
            weekday = d.get("weekday")
            if weekday is None:
                weekday = (date.weekday() + 1) % 7
            y = y0 + weekday * step
            parts.append(
                f'<rect x="{x}" y="{y}" width="11" height="11" rx="2.5" fill="var(--level{level})">'
                f"<title>{date.isoformat()}: {n} contributions</title></rect>"
            )
            month = (date.year, date.month)
            if month != last_month:
                if i - last_label >= 3:
                    parts.append(text(x, y0 - 11, date.strftime("%b"), "mono flip-faint", 9))
                    last_label = i
                last_month = month

    for wd, label in ((1, "M"), (3, "W"), (5, "F")):
        parts.append(text(x0 - 11, y0 + wd * step + 9, label, "mono flip-faint", 9, "end"))

    track_y = y0 + 7 * step + 12
    parts.append(f'<path d="M{x0} {track_y}H{x0 + grid_w}" stroke="var(--flip-line)"/>')
    parts.append(
        f'<path class="sweep" d="M{x0} {track_y}h78" stroke="var(--accent)" '
        f'stroke-width="2.2" stroke-linecap="round"/>'
    )

    legend_y = tile_y + 201
    parts.append(text(52, legend_y, f"github.com/{login}", "mono flip-faint", 9.8, extra='letter-spacing="1.1"'))
    parts.append(text(694, legend_y, "LESS", "mono flip-faint", 9, "end"))
    for i in range(5):
        parts.append(f'<rect x="{704 + i * 17}" y="{legend_y - 10}" width="12" height="12" rx="2.5" fill="var(--level{i})"/>')
    parts.append(text(794, legend_y, "MORE", "mono flip-faint", 9))
    return "".join(parts)


def extract_prior_activity(previous_svg: str) -> str | None:
    """Recover previous Activity Ledger block if the current API refresh fails."""
    match = re.search(r"<!-- FIG:05:BODY -->\n(.*?)\n<!-- FIG:05:END -->", previous_svg, re.S)
    return match.group(1) if match else None


def render_dual_tone_closer(cal: dict | None, login: str, flip_y: int, calendar_ok: bool, previous_svg: str) -> tuple[str, int]:
    """Render Section 05 — Curved Dual-Tone Flip Closer with Activity Ledger & Footer."""
    total_h = flip_y + 462
    curve_r = 40
    sheet_path = (
        f"M1 {flip_y + curve_r}"
        f"Q1 {flip_y} {1 + curve_r} {flip_y}"
        f"H{879 - curve_r}"
        f"Q879 {flip_y} 879 {flip_y + curve_r}"
        f"V{total_h}H1Z"
    )

    tile_y = flip_y + 82
    body = render_activity_body(cal, login, tile_y)
    if not calendar_ok and previous_svg:
        prior = extract_prior_activity(previous_svg)
        if prior:
            body = prior

    foot_y = flip_y + 332
    parts = [
        '<g id="section-05" role="group" aria-label="Activity ledger and footer" clip-path="url(#card-clip)">',
        f'<desc>Rolling 365-day GitHub contribution activity for {escape(login)} and portfolio closer.</desc>',
        f'<path d="{sheet_path}" fill="var(--flip-bg)"/>',
        f'<path d="M1 {flip_y + curve_r}Q1 {flip_y} {1 + curve_r} {flip_y}H{879 - curve_r}Q879 {flip_y} 879 {flip_y + curve_r}" fill="none" stroke="var(--flip-line)"/>',
        f'<text x="32" y="{flip_y + 46}" class="mono flip-faint" font-size="10.5" letter-spacing="2.2">'
        f'( 05 <tspan fill="var(--accent)">·</tspan> ACTIVITY LEDGER )</text>',
        text(848, flip_y + 46, "[ N.002 ]", "mono flip-faint", 10.5, "end", 'letter-spacing="2.2"'),
        f'<rect x="32" y="{flip_y + 58}" width="816" height="1" fill="url(#flip-rule-grad)"/>',
        "<!-- FIG:05:BODY -->",
        body,
        "<!-- FIG:05:END -->",
        f'<text x="34" y="{foot_y + 38}" class="display flip-ink" font-size="30" letter-spacing="-1.0">'
        f'Jefino<tspan fill="var(--accent)">.</tspan></text>',
        text(34, foot_y + 62, "Systems software, AI agents & clean web architecture.", "sans flip-muted", 12),
        f'<path d="M554 {foot_y + 32}H822" stroke="var(--flip-line-strong)" stroke-width="1.3"/>',
        f'<path class="flow" d="M554 {foot_y + 32}H822"/>',
        f'<g fill="var(--flip-bg)" stroke="var(--flip-muted)" stroke-width="1.4">'
        f'<circle cx="554" cy="{foot_y + 32}" r="4.5"/>'
        f'<circle cx="688" cy="{foot_y + 32}" r="4.5"/>'
        f'<circle cx="822" cy="{foot_y + 32}" r="4.5"/></g>',
        f'<circle class="footer-signal" cx="554" cy="{foot_y + 32}" r="4.5" fill="var(--accent)"/>',
        text(554, foot_y + 54, "learn", "mono flip-muted", 10, "middle"),
        text(688, foot_y + 54, "build", "mono flip-muted", 10, "middle"),
        text(822, foot_y + 54, "ship", "mono flip-muted", 10, "middle"),
        f'<path d="M32 {foot_y + 84}H848" stroke="var(--flip-line)"/>',
        text(34, foot_y + 106, "REFRESHED EVERY 6H  ·  PUBLIC + AGGREGATE ACTIVITY (UTC)", "mono flip-faint", 9.8, extra='letter-spacing="1.1"'),
        text(846, foot_y + 106, "JEFINO.IS-A.DEV", "mono flip-ink", 10.5, "end", 'font-weight="600" letter-spacing="1.6"'),
        "</g>",
    ]
    return "\n".join(parts), total_h


def compose_svg(
    user: dict | None,
    repos: list[dict] | None,
    projects: list[dict] | None,
    pr_count: int | None,
    commits: list[dict] | None,
    cal: dict | None,
    login: str,
    embed_fonts: bool,
    calendar_ok: bool,
    previous_svg: str,
) -> str:
    """Assemble the complete adaptive dual-tone profile SVG document."""
    hero_svg, y1 = render_hero(user, login)
    telemetry_svg, y2 = render_telemetry(user, repos, pr_count, login, y1)
    atlas_svg, y3 = render_atlas(projects, y2)
    motion_svg, y4 = render_work_in_motion(commits, login, y3)
    journal_svg, flip_y = render_commit_journal(commits, y4)
    closer_svg, total_h = render_dual_tone_closer(cal, login, flip_y + 14, calendar_ok, previous_svg)

    font_css = build_font_css(embed_fonts)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="880" height="{total_h}" viewBox="0 0 880 {total_h}" role="img" aria-labelledby="profile-title profile-desc">
<title id="profile-title">{escape(login)} — Editorial Telemetry Profile</title>
<desc id="profile-desc">Adaptive dual-tone animated GitHub profile for {escape(login)} featuring live telemetry, top starred repositories, language breakdown, recent commits, and rolling 365-day activity.</desc>
<style>
{font_css}
:root{{{var_block(DARK_VARS)};color-scheme:dark light}}
@media(prefers-color-scheme:light){{:root{{{var_block(LIGHT_VARS)}}}}}
.display{{font-family:'Poppins','Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;font-weight:600}}
.sans{{font-family:'Inter','Poppins',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif}}
.mono{{font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,'Liberation Mono',monospace;font-variant-numeric:tabular-nums}}
.ink{{fill:var(--ink)}}.muted{{fill:var(--muted)}}.faint{{fill:var(--faint)}}.accent-ink{{fill:var(--accent-ink)}}.warm{{fill:var(--warm)}}.ghost{{fill:var(--ghost)}}
.flip-ink{{fill:var(--flip-ink)}}.flip-muted{{fill:var(--flip-muted)}}.flip-faint{{fill:var(--flip-faint)}}
.wire{{fill:none;stroke:var(--line-strong);stroke-width:1.25}}
.flow{{fill:none;stroke:var(--accent);stroke-width:1.45;stroke-dasharray:5 9;animation:flow 3.8s linear infinite;opacity:.85}}
.pulse{{transform-box:fill-box;transform-origin:center;animation:pulse 3.2s ease-in-out infinite}}
.live-dot{{transform-box:fill-box;transform-origin:center;animation:pulse 2.4s ease-in-out infinite}}
.barflow{{fill:none;stroke:var(--ink);stroke-width:1;stroke-dasharray:4 14;animation:flow 4.5s linear infinite;opacity:.45}}
.sweep{{animation:sweep 9s ease-in-out infinite}}
.footer-signal{{animation:travel 6s ease-in-out infinite}}
@keyframes flow{{to{{stroke-dashoffset:-56}}}}
@keyframes pulse{{0%,100%{{opacity:.55;transform:scale(.82)}}50%{{opacity:1;transform:scale(1.22)}}}}
@keyframes sweep{{0%,100%{{transform:translateX(0);opacity:.45}}50%{{transform:translateX(640px);opacity:.95}}}}
@keyframes travel{{0%,100%{{transform:translateX(0)}}50%{{transform:translateX(268px)}}}}
@media(prefers-reduced-motion:reduce){{.flow,.pulse,.live-dot,.barflow,.sweep,.footer-signal{{animation:none}}}}
</style>
<defs>
<clipPath id="card-clip"><rect x="1" y="1" width="878" height="{total_h - 2}" rx="14"/></clipPath>
<pattern id="grid" width="22" height="22" patternUnits="userSpaceOnUse"><path d="M22 0H0V22" fill="none" stroke="var(--line)" stroke-width="0.6" opacity="0.48"/></pattern>
<radialGradient id="ember-glow" cx="50%" cy="50%" r="50%"><stop offset="0%" stop-color="var(--accent)" stop-opacity="var(--glow-op)"/><stop offset="100%" stop-color="var(--accent)" stop-opacity="0"/></radialGradient>
<linearGradient id="tile-sheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#ffffff" stop-opacity="var(--sheen-op)"/><stop offset="38%" stop-color="#ffffff" stop-opacity="0"/></linearGradient>
<linearGradient id="flip-tile-sheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#ffffff" stop-opacity="var(--flip-sheen-op)"/><stop offset="38%" stop-color="#ffffff" stop-opacity="0"/></linearGradient>
<linearGradient id="rule-grad" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="var(--line-strong)"/><stop offset="100%" stop-color="var(--line-strong)" stop-opacity="0"/></linearGradient>
<linearGradient id="flip-rule-grad" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="var(--flip-line-strong)"/><stop offset="100%" stop-color="var(--flip-line-strong)" stop-opacity="0"/></linearGradient>
</defs>
<rect x="1" y="1" width="878" height="{total_h - 2}" rx="14" fill="var(--bg)" stroke="var(--line)"/>
<g id="chrome-top">
{text(32, 30, "JEFINO.IS-A.DEV", "mono faint", 10.5, extra='letter-spacing="1.8"')}
<circle cx="534" cy="26" r="3.4" class="live-dot" fill="var(--success)"/>
{text(546, 30, "SYSTEMS · AI · FULL-STACK", "mono muted", 10, extra='letter-spacing="1.4"')}
{text(848, 30, "[ N.001 ]", "mono faint", 10.5, "end", 'letter-spacing="2.2"')}
<path d="M32 46H848" stroke="var(--line)"/>
</g>
{hero_svg}
{telemetry_svg}
{atlas_svg}
{motion_svg}
{journal_svg}
{closer_svg}
</svg>'''


def write_atomic(path: Path, content: str) -> bool:
    """Write file atomically only if content changed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Jefino9488 animated GitHub profile SVG.")
    parser.add_argument("--login", default=os.getenv("PROFILE_LOGIN", "Jefino9488"))
    parser.add_argument("--output", type=Path, default=ROOT / "assets/profile")
    parser.add_argument("--readme", type=Path)
    parser.add_argument("--initial", action="store_true", help="Render placeholder SVG without API calls.")
    parser.add_argument("--fixture", type=Path, help="Load profile, repos, commits, and calendar from JSON fixture.")
    parser.add_argument("--no-embed-fonts", action="store_true", help="Skip base64 WOFF2 embedding.")
    args = parser.parse_args()

    out_svg = args.output / "profile.svg"
    previous_svg = out_svg.read_text(encoding="utf-8") if out_svg.exists() else ""

    user = None
    repos = None
    pr_count = None
    commits = None
    cal = None
    calendar_ok = True

    if args.initial:
        pass
    elif args.fixture:
        data = json.loads(args.fixture.read_text(encoding="utf-8"))
        user = data.get("user")
        repos = data.get("repos")
        pr_count = data.get("pr_count")
        commits = data.get("commits", [])
        cal = data.get("calendar")
        if data.get("simulate_calendar_failure"):
            cal = None
            calendar_ok = False
    else:
        public_token = os.getenv("PROFILE_PUBLIC_TOKEN") or os.getenv("GH_TOKEN")
        calendar_token = os.getenv("PROFILE_STATS_TOKEN")
        user, repos = fetch_repos(args.login, public_token)
        try:
            pr_count = fetch_pull_requests_count(args.login, public_token)
        except (urllib.error.URLError, ValueError, KeyError, TypeError) as exc:
            print(f"::warning::PR count refresh failed ({error_label(exc)}).", file=sys.stderr)
        try:
            cal = fetch_calendar(args.login, calendar_token, os.getenv("GH_TOKEN"))
        except (urllib.error.URLError, ValueError, KeyError, TypeError) as exc:
            print(
                f"::warning::Contribution calendar refresh failed ({error_label(exc)}); retaining previous section.",
                file=sys.stderr,
            )
            calendar_ok = False
        try:
            commits = fetch_commit_history(args.login, public_token)
        except (urllib.error.URLError, ValueError, KeyError, TypeError) as exc:
            print(
                f"::warning::Commit refresh failed ({error_label(exc)}); hiding commit sections until next refresh.",
                file=sys.stderr,
            )

    if repos is not None:
        repos = [r for r in repos if is_public_repo(r)]
    projects = active_projects(repos, args.login)

    svg = compose_svg(
        user=user,
        repos=repos,
        projects=projects,
        pr_count=pr_count,
        commits=commits,
        cal=cal,
        login=args.login,
        embed_fonts=not args.no_embed_fonts,
        calendar_ok=calendar_ok,
        previous_svg=previous_svg,
    )
    write_atomic(out_svg, svg)

    if args.readme:
        encoded_login = urllib.parse.quote(args.login, safe="")
        readme_text = (
            "<!-- Generated by scripts/render_profile.py -->\n"
            f'<a href="https://jefino.is-a.dev"><img src="https://raw.githubusercontent.com/{encoded_login}/{encoded_login}/profile-output/assets/profile/profile.svg" width="100%" alt="{html.escape(args.login, quote=True)} — animated editorial telemetry profile and GitHub activity overview"></a>\n'
        )
        write_atomic(args.readme, readme_text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
