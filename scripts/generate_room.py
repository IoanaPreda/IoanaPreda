#!/usr/bin/env python3
"""Generate an animated "room" profile for a GitHub README, from live GitHub data.

It writes three kinds of picture into assets/ and rewrites the block between
the room markers in README.md:

  room-light.svg / room-dark.svg   the room, by day and by night
  terminal.svg                     a terminal that types out your real recent
                                   commits, your contribution calendar and the
                                   languages you write
  frame-N-light/dark.svg           one framed card per public repository

What the room shows:
  * the picture frames   = your first three projects (pinned on GitHub, else
                           FEATURED below), each with its own little artwork
  * books, top shelf     = your repositories (colour = language, height = commits)
  * books, lower shelf   = forks
  * the big plant        = grows a leaf for every 10 active days in the past year
  * the sticky notes     = contributions, active days and best streak
  * the window           = the weather in WEATHER_AT when the room was redrawn

Every public repository gets a card: pinned ones first, then your own repos
(most recently pushed first), then forks. A card's title and text come from
GitHub: the repo's "About" description if it has one, otherwise the title and
opening paragraph of its README. The settings below only fill gaps.
Numbers that are still zero (stars, forks) are left out instead of shown as 0.

Standard library only, so the GitHub Action needs no installs.

Usage:
    python scripts/generate_room.py            # live data
    python scripts/generate_room.py --offline  # sample data, for previews
Set GITHUB_TOKEN to raise rate limits and read your pinned repositories.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import random
import re
import sys
import textwrap
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

# ---------------------------------------------------------------- settings --
USERNAME = "IoanaPreda"
DISPLAY_NAME = "Ioana Preda"   # set to None to use the name on your GitHub profile
ROLE = "Data, product & delivery"
LOCATION = "London"            # used when your GitHub profile has no location
WEATHER_AT = (51.51, -0.13)    # what the window looks out on (London)
TAGLINE = ("I take problems from a vague question to a shipped tool: scoping it, building the data "
           "behind it, and making sure people trust and use it. Sports analytics and ESP32 tinkering on the side.")  # used when you have no GitHub bio
FEATURED = ["credible-passer", "runners-injury", "plant-watering-system"]  # used when nothing is pinned
# Optional per-repo extras. Everything else comes from GitHub.
#   "art":         the picture in its frame: football, pulse, plant, chart or code
#                  (guessed from the repo's text when left out)
#   "title" / "description": only used when GitHub has nothing for the repo
OVERRIDES = {
    "credible-passer": {"art": "football"},
    "runners-injury": {"art": "pulse"},
    "plant-watering-system": {"art": "plant"},
}
ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets"
README = ROOT / "README.md"
API = "https://api.github.com"

LANG = {
    "Python": "#3572A5", "Jupyter Notebook": "#DA5B0B", "C++": "#f34b7d",
    "C": "#555555", "Kotlin": "#A97BFF", "JavaScript": "#e8c84a",
    "TypeScript": "#3178c6", "HTML": "#e34c26", "CSS": "#663399",
    "R": "#198CE7", "Swift": "#F05138", "Shell": "#89e051", "Ruby": "#701516",
    "Java": "#b07219", "Go": "#00ADD8", "Rust": "#dea584", "PowerShell": "#4f7fc4",
    "Dockerfile": "#384d54", "SQL": "#e38c00", "TeX": "#3D6117", "Other": "#9a8f84", None: "#9a8f84",
}
FORK_BOOKS = ["#9db4d8", "#d8a39d", "#a9c9a4", "#d9c38a", "#b9a6d6", "#e0b48a"]

THEMES = {
    "light": dict(
        wall="#f0e6d8", wall_line="#e6d9c6", shade_op=0.07,
        floor="#d3b693", floor_band="#c4a47f", floor_line="#bf9f7b",
        ink="#2a1c13", sub="#6b5847", pill="#fffaf2",
        hill="#9cc086", hill2="#86b06f",
        window="#ffffff", window_edge="#e2d4c2",
        frame="#3a2a1f", f1="#f8e6c8", f2="#dce9df", f3="#e3dff5",
        shelf="#835c41", desk="#835c41", desk_edge="#6a4931",
        rug1="#e3a07c", rug2="#eebd9f", cork="#d2aa73", cork_edge="#8a6440",
        pot="#c8613f", pot_rim="#b4532f", card_bg="#f7f0e6",
    ),
    "dark": dict(
        wall="#2b2433", wall_line="#342c3e", shade_op=0.18,
        floor="#4a3a30", floor_band="#3e3028", floor_line="#3a2c24",
        ink="#f3e9dc", sub="#bcab9a", pill="#3a3142",
        hill="#26402f", hill2="#203828",
        window="#e3d8cb", window_edge="#4a4052",
        frame="#17110d", f1="#d9c3a0", f2="#b9c9bd", f3="#c2bcd9",
        shelf="#5e4130", desk="#5e4130", desk_edge="#4a3224",
        rug1="#8d5a44", rug2="#a06a52", cork="#9c7a50", cork_edge="#5e4130",
        pot="#a24e33", pot_rim="#8c4229", card_bg="#2f2838",
    ),
}
SKIES = {  # (day top, day bottom, night top, night bottom)
    "clear": ("#a9cdea", "#f4e2c4", "#0f1b36", "#34416a"),
    "partly": ("#b4d0e6", "#f1e3cc", "#141d33", "#363f5e"),
    "cloudy": ("#b9c3cc", "#e5e1d8", "#1c2333", "#3a4152"),
    "rain": ("#9eabb7", "#d3d4d0", "#161c29", "#30374a"),
    "storm": ("#7d8896", "#b9bcbd", "#11151f", "#272c3b"),
    "snow": ("#c9d6e2", "#f1f2f2", "#1d2538", "#4a5470"),
    "fog": ("#d3d6d5", "#ece8e0", "#262a33", "#454a55"),
}
# The character: fair skin, dark brown hair, cream hoodie.
SKIN, SKIN_SHADE, BLUSH = "#f8dcc8", "#ecc3a9", "#f0a493"
HAIR, HAIR_HI = "#43281a", "#6a3f2a"
HOODIE, HOODIE_SHADE, HOODIE_ARM = "#eee5d3", "#d9cdb5", "#e4d9c3"
JEANS, JEANS_SHADE = "#5a6c86", "#4a5a72"

SERIF = "Georgia, 'Iowan Old Style', 'Palatino Linotype', 'DejaVu Serif', serif"
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
HAND = "'Segoe Print', 'Bradley Hand', 'Comic Sans MS', 'Chalkboard SE', cursive"


# -------------------------------------------------------------- data fetch --
def _request(url: str, token: str | None = None, data: bytes | None = None):
    req = urllib.request.Request(url, data=data)
    req.add_header("User-Agent", "profile-room")
    if url.startswith(API):
        req.add_header("Accept", "application/vnd.github+json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
    r = urllib.request.urlopen(req, timeout=30)
    with r:
        return r.read(), r.headers


def _json(url: str, token: str | None = None, data: bytes | None = None):
    return json.loads(_request(url, token, data)[0])


def _commit_count(name: str, token: str | None) -> int:
    body, headers = _request(f"{API}/repos/{USERNAME}/{name}/commits?per_page=1", token)
    m = re.search(r'[?&]page=(\d+)>; rel="last"', headers.get("Link") or "")
    return int(m.group(1)) if m else len(json.loads(body))


def _clean_md(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__|`)", "", text)
    text = re.sub(r"(?<![\w*])[*_]([^*_]+)[*_](?![\w*])", r"\1", text)
    return html.unescape(re.sub(r"\s+", " ", text)).strip()


def parse_readme(md: str) -> tuple[str, str]:
    """(short title, opening paragraph) from a README's markdown."""
    title, para, in_code = "", [], False
    for raw in md.splitlines():
        line = raw.strip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if not title and re.match(r"#\s", line):
            full = _clean_md(line.lstrip("#"))
            full = re.sub(r"^[^\w]+", "", full)  # leading emoji or symbols
            title = re.split(r"\s[—–-]\s|:\s", full)[0].strip()
            continue
        if line.startswith(">"):
            if line.startswith("> [!"):
                continue
            line = line.lstrip("> ").strip()
        if not line:
            if para:
                break
            continue
        if line.startswith(("#", "![", "[![", "<", "|", "---", "===", "- ", "* ", "1.")):
            if para:
                break
            continue
        para.append(line)
    return title, _clean_md(" ".join(para))


def summarise(text: str, limit: int = 160) -> str:
    """The first sentence, shortened at a comma if it is too long."""
    first = re.split(r"(?<=[.!?])\s", text.strip())[0]
    if len(first) <= limit:
        return first
    cut = first.rfind(", ", 0, limit)
    if cut > limit // 2:
        return first[:cut] + "."
    return first[:limit - 1].rsplit(" ", 1)[0] + "…"


def _readme(name: str, token: str | None) -> tuple[str, str]:
    for url in (f"{API}/repos/{USERNAME}/{name}/readme", f"https://raw.githubusercontent.com/{USERNAME}/{name}/HEAD/README.md"):
        try:
            req = urllib.request.Request(url)
            req.add_header("User-Agent", "profile-room")
            if url.startswith(API):
                req.add_header("Accept", "application/vnd.github.raw")
                if token:
                    req.add_header("Authorization", f"Bearer {token}")
            with urllib.request.urlopen(req, timeout=30) as r:
                return parse_readme(r.read().decode("utf-8", "replace"))
        except Exception:
            continue
    return "", ""


def _scrape_calendar() -> list[tuple[str, int]]:
    """The public contribution calendar, read from the profile page's HTML."""
    page = _request(f"https://github.com/users/{USERNAME}/contributions")[0].decode("utf-8", "replace")
    dates = {cid: d for d, cid in re.findall(r'data-date="([\d-]+)" id="(contribution-day-component-[\d-]+)"', page)}
    days = {}
    for cid, tip in re.findall(r'for="(contribution-day-component-[\d-]+)"[^>]*>([^<]*)<', page):
        m = re.match(r"\s*(\d+|No) contributions?", tip)
        if cid in dates and m:
            days[dates[cid]] = 0 if m.group(1) == "No" else int(m.group(1))
    return sorted(days.items())


WMO = [  # Open-Meteo weather codes -> (kind, words)
    ({0}, "clear", "clear sky"), ({1}, "partly", "mainly clear"), ({2}, "partly", "partly cloudy"),
    ({3}, "cloudy", "overcast"), ({45, 48}, "fog", "foggy"), (set(range(51, 58)), "rain", "drizzle"),
    (set(range(61, 68)), "rain", "rain"), ({80, 81, 82}, "rain", "showers"),
    (set(range(71, 78)) | {85, 86}, "snow", "snow"), ({95, 96, 99}, "storm", "thunderstorms"),
]


def fetch_weather() -> dict | None:
    lat, lon = WEATHER_AT
    try:
        cur = _json(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                    "&current=temperature_2m,weather_code")["current"]
    except Exception as e:
        print("Weather unavailable:", e, file=sys.stderr)
        return None
    code = int(cur.get("weather_code", 0))
    kind, words = next(((k, w) for codes, k, w in WMO if code in codes), ("cloudy", "cloudy"))
    return dict(kind=kind, words=words, temp=round(cur.get("temperature_2m", 0)), date=dt.date.today().isoformat())


def fetch_live() -> dict:
    token = os.environ.get("GITHUB_TOKEN")
    user = _json(f"{API}/users/{USERNAME}", token)
    raw = _json(f"{API}/users/{USERNAME}/repos?per_page=100&type=owner", token)
    repos = []
    for r in raw:
        if r["name"].lower() == USERNAME.lower() or r.get("archived"):
            continue
        item = dict(name=r["name"], fork=r["fork"], stars=r["stargazers_count"], forks=r["forks_count"],
                    language=r["language"], description=r["description"] or "", pushed=r["pushed_at"][:10],
                    languages={}, commits=0, recent=[], parent="")
        item["readme_title"], item["readme_text"] = _readme(r["name"], token)
        if r["fork"]:
            try:
                item["parent"] = _json(f"{API}/repos/{USERNAME}/{r['name']}", token).get("parent", {}).get("full_name", "")
            except Exception as e:
                print(f"Parent of {r['name']} unavailable:", e, file=sys.stderr)
        else:
            try:
                item["languages"] = _json(f"{API}/repos/{USERNAME}/{r['name']}/languages", token)
                log = _json(f"{API}/repos/{USERNAME}/{r['name']}/commits?per_page=8", token)
                item["recent"] = [dict(sha=c["sha"][:7], msg=c["commit"]["message"].splitlines()[0],
                                       date=c["commit"]["author"]["date"][:10]) for c in log]
                item["commits"] = _commit_count(r["name"], token)
            except Exception as e:
                print(f"Details for {r['name']} unavailable:", e, file=sys.stderr)
        repos.append(item)

    calendar, pinned = [], []
    if token:  # pinned repos + calendar via GraphQL
        q = {"query": "query($l:String!){user(login:$l){"
                      "pinnedItems(first:6,types:REPOSITORY){nodes{... on Repository{name owner{login}}}}"
                      "contributionsCollection{contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}",
             "variables": {"l": USERNAME}}
        try:
            res = _json(f"{API}/graphql", token, json.dumps(q).encode())
            if res.get("errors"):
                print("GraphQL errors:", res["errors"], file=sys.stderr)
            u = res["data"]["user"]
            calendar = [(d["date"], d["contributionCount"]) for w in u["contributionsCollection"]
                        ["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
            pinned = [n["name"] for n in u["pinnedItems"]["nodes"]
                      if n and n["owner"]["login"].lower() == USERNAME.lower()]
        except Exception as e:
            print("GraphQL unavailable:", e, file=sys.stderr)
    if not calendar:
        try:
            calendar = _scrape_calendar()
        except Exception as e:
            print("Contribution calendar unavailable:", e, file=sys.stderr)

    return dict(name=user.get("name"), bio=(user.get("bio") or "").strip(),
                location=(user.get("location") or "").strip(), pinned=pinned,
                repos=repos, calendar=calendar, weather=fetch_weather())


def sample_data() -> dict:
    rnd = random.Random(7)
    today = dt.date.today()
    calendar = [((today - dt.timedelta(days=i)).isoformat(), rnd.choice([0, 0, 0, 1, 2, 3, 5, 8]))
                for i in range(364, -1, -1)]

    def repo(name, lang, langs, commits, msgs, fork=False, title="", text=""):
        return dict(name=name, fork=fork, stars=0, forks=0, language=lang, description="",
                    pushed=today.isoformat(), languages=langs, commits=commits, readme_title=title,
                    readme_text=text, parent="TheOdinProject/" + name if fork else "",
                    recent=[dict(sha=f"{rnd.getrandbits(28):07x}", msg=m,
                                 date=(today - dt.timedelta(days=3 * i + 1)).isoformat()) for i, m in enumerate(msgs)])
    return dict(
        name=None, bio="", location="", pinned=[],
        weather=dict(kind="rain", words="light rain", temp=9, date=today.isoformat()),
        calendar=calendar,
        repos=[
            repo("credible-passer", "HTML", {"HTML": 854523, "Python": 65414}, 5,
                 ["Remove unused code", "Replace dashboard with custom html", "Add Streamlit dashboard"]),
            repo("runners-injury", "Python", {"Python": 83065, "PowerShell": 2342}, 17,
                 ["Improve calories estimation", "Add weight estimation", "Improve portion size"]),
            repo("plant-watering-system", "Kotlin", {"Kotlin": 24221, "C++": 9865}, 14,
                 ["Add LICENSE, remove leftover backup and stub tests", "Update readme.md and add autokill"]),
            repo("javascript-exercises", None, {}, 0, [], fork=True, title="JavaScript Exercises",
                 text="These JavaScript exercises are intended to complement the JavaScript content on The Odin Project (TOP)."),
            repo("css-exercises", None, {}, 0, [], fork=True, title="CSS Exercises",
                 text="These exercises consist of a series of CSS-related tasks."),
        ],
    )


# ------------------------------------------------------------ derived data --
def _mix(hex_a: str, hex_b: str, t: float) -> str:
    a = [int(hex_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def _wrap(text: str, width: int, max_lines: int) -> list[str]:
    lines = textwrap.wrap(text, width) or [""]
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,;: ") + "…"
    return lines


REPOS: dict[str, dict] = {}  # filled in main(), so a title can be looked up by repo name


def _title(name: str) -> str:
    """The README's own title when it is short enough for a card, else the repo name."""
    rt = REPOS.get(name, {}).get("readme_title", "")
    if rt and len(rt) <= 26:
        return rt
    return OVERRIDES.get(name, {}).get("title", name)


def _description(repo: dict) -> str:
    return (repo.get("description") or summarise(repo.get("readme_text") or "")
            or OVERRIDES.get(repo["name"], {}).get("description") or "No description yet.")


def _art_kind(repo: dict) -> str:
    if "art" in OVERRIDES.get(repo["name"], {}):
        return OVERRIDES[repo["name"]]["art"]
    text = f"{repo['name']} {_title(repo['name'])} {_description(repo)}".lower()
    for kind, words in (("football", ("football", "soccer", "passer", "goal")),
                        ("pulse", ("run", "injur", "health", "fitness", "heart")),
                        ("plant", ("plant", "water", "garden", "esp32", "iot")),
                        ("chart", ("data", "model", "analytics", "predict", r"ml", "machine learning"))):
        if any(re.search(rf"{w}", text) for w in words):
            return kind
    return "code"


def _when(date: str) -> str:
    d = dt.date.fromisoformat(date[:10])
    return f"{d.day} {d.strftime('%b')} {d.year}"


def identity(data: dict) -> tuple[str, str, str]:
    name = DISPLAY_NAME or data.get("name") or USERNAME
    location = data.get("location") or LOCATION
    subtitle = " · ".join(p for p in (ROLE, location) if p)
    return name, subtitle, data.get("bio") or TAGLINE


def ordered_repos(data: dict) -> list[dict]:
    """Every public repo: pinned (else FEATURED) first, then your own by latest
    push, then forks."""
    by_name = {r["name"]: r for r in data["repos"]}
    names = [n for n in data.get("pinned", []) if n in by_name] or [n for n in FEATURED if n in by_name]
    rest = sorted((r for r in data["repos"] if r["name"] not in names),
                  key=lambda r: (r["fork"], r["pushed"] and -dt.date.fromisoformat(r["pushed"]).toordinal()))
    return [by_name[n] for n in names] + rest


def featured_repos(data: dict) -> list[dict]:
    return ordered_repos(data)[:3]


def calendar_stats(cal: list[tuple[str, int]]) -> dict:
    counts = [c for _, c in cal]
    best = run = 0
    for c in counts:
        run = run + 1 if c else 0
        best = max(best, run)
    tail = counts[:-1] if counts and counts[-1] == 0 else counts  # today may not have started yet
    current = 0
    for c in reversed(tail):
        if not c:
            break
        current += 1
    return dict(total=sum(counts), active=sum(1 for c in counts if c), best=best, current=current)


def language_mix(repos: list[dict]) -> list[tuple[str, float]]:
    """Share of each language, every repo weighted equally (so one big generated
    HTML file does not drown everything else)."""
    own = [r for r in repos if not r["fork"] and (r["languages"] or r["language"])]
    mix: dict[str, float] = {}
    for r in own:
        langs = r["languages"] or {r["language"]: 1}
        tot = sum(langs.values()) or 1
        for lang, size in langs.items():
            mix[lang] = mix.get(lang, 0) + size / tot / len(own)
    out = sorted(mix.items(), key=lambda kv: -kv[1])
    small = sum(v for _, v in out if v < 0.03)
    out = [(k, v) for k, v in out if v >= 0.03]
    if small:
        out.append(("Other", small))
    return out


def recent_commits(repos: list[dict], n: int = 6, per_repo: int = 2) -> list[dict]:
    """The newest commits, at most per_repo from each repository so they all get a turn."""
    rows = []
    for r in repos:
        if not r["fork"]:
            mine = [c for c in r["recent"] if not c["msg"].lower().startswith("merge")]
            rows += [dict(c, repo=r["name"]) for c in mine[:per_repo]]
    return sorted(rows, key=lambda c: c["date"], reverse=True)[:n]


# ----------------------------------------------------------- frame artwork --
def art(kind: str, x: float, y: float, s: float = 1.0) -> str:
    """A small artwork drawn in a 60 x 80 box, placed at (x, y) and scaled by s."""
    ink = "#2a1c13"
    if kind == "football":
        g = ['<rect x="7" y="8" width="46" height="64" rx="2" fill="#5fa86b"/>']
        g += [f'<rect x="7" y="{8 + 8 * k}" width="46" height="8" fill="#6db679"/>' for k in range(0, 8, 2)]
        g.append('<g fill="none" stroke="#fff" stroke-width="1.3" opacity=".95"><rect x="10" y="11" width="40" height="58"/>'
                 '<line x1="10" y1="40" x2="50" y2="40"/><circle cx="30" cy="40" r="7"/>'
                 '<rect x="20" y="11" width="20" height="9"/><rect x="20" y="60" width="20" height="9"/></g>')
        g.append(f'<circle cx="38" cy="50" r="4.4" fill="#fff" stroke="{ink}" stroke-width=".9"/>'
                 f'<circle cx="38" cy="50" r="1.5" fill="{ink}"/>')
        g.append('<path d="M14,26 Q24,18 37,48" fill="none" stroke="#f3c74b" stroke-width="1.4" stroke-dasharray="2.5 2"/>')
    elif kind == "pulse":
        g = ['<circle cx="30" cy="34" r="17" fill="#f6c26b" opacity=".85"/>',
             '<path d="M4,62 Q30,52 56,62 M4,70 Q30,60 56,70" fill="none" stroke="#c8613f" stroke-width="2"/>',
             '<polyline points="4,44 17,44 21,38 25,52 30,20 35,58 40,44 56,44" fill="none" stroke="#d9583b" '
             'stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/>']
    elif kind == "plant":
        g = ['<path d="M30,56 C30,46 30,40 30,32" stroke="#3f7a4b" stroke-width="2" fill="none"/>',
             '<ellipse cx="22" cy="40" rx="9" ry="4.5" transform="rotate(-30 22 40)" fill="#5f9e69"/>',
             '<ellipse cx="38" cy="36" rx="9" ry="4.5" transform="rotate(25 38 36)" fill="#4f8a5b"/>',
             '<ellipse cx="30" cy="28" rx="4.5" ry="8" fill="#5f9e69"/>',
             '<path d="M19,56 h22 l-3,16 h-16 Z" fill="#c8613f"/><rect x="17" y="53" width="26" height="5" rx="1.5" fill="#b4532f"/>',
             '<path d="M47,10 C47,10 41,18 41,22 a6,6 0 0 0 12,0 C53,18 47,10 47,10 Z" fill="#5aa9e6"/>',
             f'<g fill="none" stroke="{ink}" stroke-width="1.6" stroke-linecap="round">'
             '<path d="M8,24 a10,10 0 0 1 14,0"/><path d="M11,28 a5.5,5.5 0 0 1 8,0"/></g>',
             f'<circle cx="15" cy="31" r="1.6" fill="{ink}"/>']
    elif kind == "chart":
        g = [f'<rect x="{10 + i * 11}" y="{66 - h}" width="8" height="{h}" rx="1.5" fill="{c}"/>'
             for i, (h, c) in enumerate(((16, "#9db4d8"), (28, "#6f93c9"), (22, "#9db4d8"), (40, "#3572A5")))]
        g.append(f'<polyline points="12,46 23,36 34,40 46,20" fill="none" stroke="#d9583b" stroke-width="2" stroke-linejoin="round"/>'
                 f'<line x1="7" y1="67" x2="53" y2="67" stroke="{ink}" stroke-width="1.5"/>')
    else:
        g = [f'<text x="30" y="48" font-family="{MONO}" font-size="20" font-weight="700" text-anchor="middle" fill="{ink}">&lt;/&gt;</text>']
    return f'<g transform="translate({x:.1f},{y:.1f}) scale({s:.3f})">{"".join(g)}</g>'


# ---------------------------------------------------------------- the room --
W, H = 1000, 570
FLOOR_Y = 422
ROOM_CSS = """
.cloud { animation: drift 40s linear infinite; }
.cloud2 { animation-duration: 55s; animation-delay: -22s; }
.cloud3 { animation-duration: 47s; animation-delay: -35s; }
@keyframes drift { from { transform: translateX(-140px); } to { transform: translateX(260px); } }
.rain { animation: fall .8s linear infinite; }
@keyframes fall { from { transform: translate(0, -60px); } to { transform: translate(-8px, 60px); } }
.snow { animation: snowfall 7s linear infinite; }
@keyframes snowfall { from { transform: translate(0, -120px); } to { transform: translate(10px, 120px); } }
.fogband { animation: fogdrift 14s ease-in-out infinite alternate; }
@keyframes fogdrift { from { transform: translateX(-30px); } to { transform: translateX(30px); } }
.flash { animation: flash 6s infinite; }
@keyframes flash { 0%, 90%, 94%, 100% { opacity: 0; } 91%, 93% { opacity: .9; } }
.star, .bulb { animation: twinkle 2.6s ease-in-out infinite alternate; }
@keyframes twinkle { from { opacity: .3; } to { opacity: 1; } }
.leaf { transform-origin: 160px 474px; animation: sway 4.5s ease-in-out infinite alternate; }
@keyframes sway { from { transform: rotate(-1.6deg); } to { transform: rotate(1.6deg); } }
.eyes { transform-box: fill-box; transform-origin: center; animation: blink 5.5s infinite; }
@keyframes blink { 0%, 93%, 100% { transform: scaleY(1); } 95% { transform: scaleY(.1); } }
.head { animation: nod 4s ease-in-out infinite alternate; }
@keyframes nod { from { transform: translateY(0); } to { transform: translateY(1.6px); } }
.hand { animation: type .32s ease-in-out infinite alternate; }
.hand2 { animation-delay: -.16s; }
@keyframes type { from { transform: translateY(0); } to { transform: translateY(-2px); } }
.tail { transform-box: fill-box; transform-origin: 0% 100%; animation: swish 2.4s ease-in-out infinite alternate; }
@keyframes swish { from { transform: rotate(-10deg); } to { transform: rotate(12deg); } }
.wag { animation-duration: .45s; }
.breathe { transform-box: fill-box; transform-origin: 50% 100%; animation: breathe 3.6s ease-in-out infinite alternate; }
@keyframes breathe { from { transform: scaleY(1); } to { transform: scaleY(1.06); } }
.zz { animation: zz 4s ease-out infinite; }
.zz2 { animation-delay: -2s; }
@keyframes zz { 0% { transform: translate(0, 0); opacity: 0; } 20% { opacity: 1; } 100% { transform: translate(14px, -30px); opacity: 0; } }
.steam { animation: steam 3.2s ease-in-out infinite; }
.steam2 { animation-delay: -1.6s; }
@keyframes steam { 0% { transform: translateY(4px); opacity: 0; } 40% { opacity: .7; } 100% { transform: translateY(-12px); opacity: 0; } }
.duck { transform-box: fill-box; transform-origin: 50% 100%; animation: wobble 3s ease-in-out infinite alternate; }
@keyframes wobble { from { transform: rotate(-4deg); } to { transform: rotate(4deg); } }
.glow { animation: flicker 5s ease-in-out infinite alternate; }
@keyframes flicker { from { opacity: .8; } to { opacity: 1; } }
@media (prefers-reduced-motion: reduce) { * { animation: none !important; } }
"""


def _lights(night: bool) -> list[str]:
    o = ['<path d="M285,8 Q580,64 875,8" fill="none" stroke="#5a4a3c" stroke-width="1.6"/>']
    cols = ["#ffcf6b", "#ff8f70", "#9fd8a8", "#8fc7ff", "#f6a5c8"]
    n = 15
    for i in range(1, n):
        t = i / n
        x = (1 - t) ** 2 * 285 + 2 * (1 - t) * t * 580 + t * t * 875
        y = (1 - t) ** 2 * 8 + 2 * (1 - t) * t * 64 + t * t * 8
        c = cols[i % len(cols)]
        if night:
            o.append(f'<circle class="bulb" style="animation-delay:-{(i * .37) % 2.6:.2f}s" cx="{x:.1f}" cy="{y + 7:.1f}" r="10" fill="url(#bulbglow)"/>')
        fill = c if night else _mix(c, "#ffffff", .45)
        o.append(f'<rect x="{x - 2:.1f}" y="{y - 1:.1f}" width="4" height="4" fill="#5a4a3c"/>'
                 f'<ellipse cx="{x:.1f}" cy="{y + 7:.1f}" rx="3.6" ry="5" fill="{fill}"/>')
    return o


def _window(t: dict, night: bool, weather: dict | None) -> list[str]:
    kind = (weather or {}).get("kind", "clear")
    top, bottom = SKIES.get(kind, SKIES["clear"])[2:] if night else SKIES.get(kind, SKIES["clear"])[:2]
    o = ['<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
         f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient></defs>']
    outer = "M70,318 V175 A96,96 0 0 1 262,175 V318 Z"
    inner = "M81,307 V175 A85,85 0 0 1 251,175 V307 Z"
    o.append(f'<clipPath id="pane"><path d="{inner}"/></clipPath>')
    o.append(f'<path d="{outer}" fill="{t["window"]}" stroke="{t["window_edge"]}" stroke-width="3"/>')
    o.append('<g clip-path="url(#pane)">')
    o.append(f'<path d="{inner}" fill="url(#sky)"/>')
    rnd = random.Random(3)
    if night and kind in ("clear", "partly"):
        for _ in range(18):
            o.append(f'<circle class="star" style="animation-delay:-{rnd.uniform(0, 3):.1f}s" '
                     f'cx="{rnd.uniform(86, 246):.0f}" cy="{rnd.uniform(95, 240):.0f}" r="{rnd.uniform(.8, 1.8):.1f}" fill="#fff7d6"/>')
    if kind in ("clear", "partly"):
        if night:
            o.append('<circle cx="206" cy="150" r="19" fill="#f6efd2"/><circle cx="216" cy="143" r="17" fill="url(#sky)"/>')
        else:
            o.append('<circle cx="206" cy="160" r="23" fill="#f6d27a"/>')
    cloud_col = {"clear": "#ffffff", "partly": "#ffffff", "cloudy": "#eef0f2", "rain": "#d5d9de",
                 "storm": "#9aa1ab", "snow": "#f4f6f8", "fog": "#ffffff"}[kind]
    if night:
        cloud_col = _mix(cloud_col, "#20263a", .65)
    clouds = {"clear": 2, "partly": 3, "cloudy": 5, "rain": 5, "storm": 5, "snow": 4, "fog": 0}[kind]
    cover = {"clear": 0, "partly": 2, "cloudy": 7, "rain": 7, "storm": 7, "snow": 6, "fog": 0}[kind]
    for x, y, s in [(100, 112, 1.5), (190, 104, 1.6), (145, 136, 1.4), (230, 140, 1.2),
                    (95, 160, 1.2), (180, 170, 1.1), (130, 190, 1.0)][:cover]:
        o.append(f'<g transform="translate({x},{y}) scale({s})" fill="{_mix(cloud_col, "#000000", .06)}" opacity=".95">'
                 '<ellipse cx="0" cy="0" rx="24" ry="9.5"/><ellipse cx="12" cy="-7" rx="13" ry="10.5"/>'
                 '<ellipse cx="-10" cy="-4" rx="11" ry="8.5"/></g>')
    spots = [(60, 128, 1.0), (10, 190, .8), (110, 160, 1.25), (-20, 110, 1.4), (150, 210, 1.1)]
    for i, (x, y, s) in enumerate(spots[:clouds]):
        o.append(f'<g class="cloud cloud{i % 3 + 1}"><g transform="translate({x},{y}) scale({s})" fill="{cloud_col}" opacity=".92">'
                 '<ellipse cx="0" cy="0" rx="24" ry="9.5"/><ellipse cx="12" cy="-7" rx="13" ry="10.5"/>'
                 '<ellipse cx="-10" cy="-4" rx="11" ry="8.5"/></g></g>')
    o.append(f'<ellipse cx="110" cy="330" rx="120" ry="58" fill="{t["hill2"]}"/>')
    o.append(f'<ellipse cx="200" cy="335" rx="130" ry="62" fill="{t["hill"]}"/>')
    if kind in ("rain", "storm"):
        for _ in range(34):
            x, y = rnd.uniform(75, 265), rnd.uniform(90, 300)
            o.append(f'<line class="rain" style="animation-delay:-{rnd.uniform(0, .8):.2f}s" x1="{x:.0f}" y1="{y:.0f}" '
                     f'x2="{x - 3:.0f}" y2="{y + 11:.0f}" stroke="{"#cfe3f5" if night else "#7f9bb5"}" stroke-width="1.4" '
                     'stroke-linecap="round" opacity=".8"/>')
    if kind == "storm":
        o.append('<polygon class="flash" points="180,120 166,170 178,170 168,215 196,158 183,158 194,120" fill="#fff6c2"/>')
    if kind == "snow":
        for _ in range(30):
            o.append(f'<circle class="snow" style="animation-delay:-{rnd.uniform(0, 7):.1f}s" cx="{rnd.uniform(78, 260):.0f}" '
                     f'cy="{rnd.uniform(90, 300):.0f}" r="{rnd.uniform(1.2, 2.6):.1f}" fill="#ffffff" opacity=".9"/>')
    if kind == "fog":
        for i, y in enumerate((150, 200, 250, 290)):
            o.append(f'<rect class="fogband" style="animation-delay:-{i * 3}s" x="40" y="{y}" width="260" height="22" rx="11" '
                     f'fill="#ffffff" opacity="{.35 if night else .55}"/>')
    o.append('</g>')
    o.append(f'<rect x="163" y="90" width="6" height="217" fill="{t["window"]}"/>')
    o.append(f'<rect x="81" y="213" width="170" height="6" fill="{t["window"]}"/>')
    o.append(f'<rect x="60" y="316" width="212" height="9" rx="3" fill="{t["window"]}" stroke="{t["window_edge"]}" stroke-width="1.5"/>')
    if weather:
        label = f'{LOCATION} · {weather["temp"]}°C · {weather["words"]} · {_when(weather["date"])[:-5]}'
        o.append(f'<text x="166" y="345" font-family="{SANS}" font-size="13" text-anchor="middle" fill="{t["sub"]}">{escape(label)}</text>')
    return o


def _frames(t: dict, repos: list[dict]) -> list[str]:
    o = []
    slots = [(310, 70, 69, 91, t["f1"]), (395, 88, 90, 89, t["f2"]), (500, 75, 68, 93, t["f3"])]
    for (x, y, w, h, fill), repo in zip(slots, repos):
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{t["frame"]}" stroke-width="5.5"/>')
        s = min((w - 6) / 60, (h - 6) / 80)
        o.append(art(_art_kind(repo), x + (w - 60 * s) / 2, y + (h - 80 * s) / 2, s))
    return o


def _book(x: float, base: float, w: float, h: float, col: str) -> str:
    return (f'<rect x="{x:.1f}" y="{base - h:.1f}" width="{w:.1f}" height="{h:.1f}" rx="2" fill="{col}"/>'
            f'<rect x="{x:.1f}" y="{base - h + 6:.1f}" width="{w:.1f}" height="2" fill="#fff" opacity=".35"/>'
            f'<rect x="{x:.1f}" y="{base - 9:.1f}" width="{w:.1f}" height="2" fill="#fff" opacity=".25"/>')


def _shelves(t: dict, data: dict) -> list[str]:
    o = []
    for y in (173, 254):
        o.append(f'<rect x="680" y="{y}" width="240" height="10" rx="3" fill="{t["shelf"]}"/>'
                 f'<rect x="684" y="{y + 10}" width="232" height="3" fill="#000" opacity=".12"/>')
    own = sorted((r for r in data["repos"] if not r["fork"]), key=lambda r: (-r["commits"], r["name"]))[:7]
    x = 692
    for r in own:
        h = min(60, 34 + 8 * math.log1p(r["commits"]))
        o.append(_book(x, 173, 20, h, LANG.get(r["language"], LANG[None])))
        x += 24
    # a stack of lying books, then a cactus or (once there are stars) a trophy
    o.append(f'<rect x="{x + 6}" y="161" width="44" height="12" rx="2" fill="#c8613f"/>'
             f'<rect x="{x + 10}" y="151" width="38" height="10" rx="2" fill="#e0b48a"/>')
    stars = sum(r["stars"] for r in data["repos"])
    if stars:
        o.append('<g fill="#d9b54a"><path d="M871,140 h26 v6 c0,10 -6,16 -13,16 c-7,0 -13,-6 -13,-16 Z"/>'
                 '<path d="M871,143 c-8,0 -8,10 1,11 M897,143 c8,0 8,10 -1,11" fill="none" stroke="#d9b54a" stroke-width="2.4"/>'
                 '<rect x="882" y="161" width="4" height="7"/><rect x="876" y="167" width="16" height="6" rx="1.5" fill="#2a1c13"/></g>'
                 f'<text x="884" y="197" font-family="{SANS}" font-size="11" text-anchor="middle" fill="{t["sub"]}">★ {stars}</text>')
    else:
        o.append('<rect x="878" y="138" width="11" height="26" rx="5.5" fill="#5f9e69"/>'
                 '<path d="M878,150 h-5 a3,3 0 0 1 -3,-3 v-6" fill="none" stroke="#5f9e69" stroke-width="5" stroke-linecap="round"/>'
                 '<path d="M889,146 h5 a3,3 0 0 0 3,-3 v-4" fill="none" stroke="#5f9e69" stroke-width="5" stroke-linecap="round"/>'
                 '<circle cx="883.5" cy="137" r="2.4" fill="#f4a3b5"/>'
                 '<path d="M873,162 h21 l-2,11 h-17 Z" fill="#c8613f"/>')
    # lower shelf: an ESP32 dev board, then forks
    o.append('<g><rect x="692" y="234" width="44" height="20" rx="2" fill="#2f7d4f"/>'
             '<rect x="700" y="237" width="20" height="14" rx="1" fill="#c3c7cd"/>'
             '<rect x="722" y="240" width="9" height="9" rx="1" fill="#1f2328"/>'
             '<path d="M701,239 h3 v3 h3 v-3 h3 v3 h3 v-3 h3" fill="none" stroke="#8f959c" stroke-width="1"/>'
             + "".join(f'<circle cx="{695 + i * 4.2:.1f}" cy="252" r=".9" fill="#f3c74b"/>' for i in range(10)) + '</g>')
    forks = sorted((r for r in data["repos"] if r["fork"]), key=lambda r: r["name"])[:7]
    x = 904
    for i, r in enumerate(forks):
        x -= 21
        col = LANG[r["language"]] if r["language"] and r["language"] in LANG else FORK_BOOKS[i % len(FORK_BOOKS)]
        o.append(_book(x, 254, 18, 34 + (i % 3) * 5, col))
    return o


def _corkboard(t: dict, stats: dict) -> list[str]:
    o = [f'<rect x="702" y="282" width="222" height="104" rx="5" fill="{t["cork"]}" stroke="{t["cork_edge"]}" stroke-width="5"/>']
    rnd = random.Random(11)
    for _ in range(40):
        o.append(f'<circle cx="{rnd.uniform(708, 918):.0f}" cy="{rnd.uniform(288, 380):.0f}" r=".9" fill="#000" opacity=".12"/>')
    notes = [(stats["total"], "past year", "#f7e08a", -4), (stats["active"], "active days", "#f4b6b0", 3),
             (stats["best"], "day streak", "#bfe3c9", -2)]
    for i, (num, label, col, tilt) in enumerate(notes):
        x, y = 714 + i * 70, 293
        o.append(f'<g transform="rotate({tilt} {x + 31} {y + 41})">'
                 f'<rect x="{x}" y="{y}" width="62" height="82" fill="#000" opacity=".12" transform="translate(2,3)"/>'
                 f'<rect x="{x}" y="{y}" width="62" height="82" fill="{col}"/>'
                 f'<text x="{x + 31}" y="{y + 44}" font-family="{HAND}" font-size="{25 if num < 1000 else 20}" font-weight="700" '
                 f'text-anchor="middle" fill="#2a1c13">{num}</text>'
                 f'<text x="{x + 31}" y="{y + 66}" font-family="{HAND}" font-size="11" text-anchor="middle" fill="#3d2c20">{label}</text>'
                 f'<circle cx="{x + 31}" cy="{y + 7}" r="4" fill="#d9583b"/><circle cx="{x + 30}" cy="{y + 6}" r="1.3" fill="#fff" opacity=".7"/></g>')
    return o


def _floor_plant(t: dict, stats: dict) -> list[str]:
    n = max(4, min(12, 3 + stats["active"] // 10))
    rnd = random.Random(5)
    bx, by = 160, 474
    o = []
    for i in range(n):
        a = math.radians(-162 + 144 * i / (n - 1))
        ln = rnd.uniform(58, 78) if abs(math.degrees(a) + 90) < 50 else rnd.uniform(68, 96)
        ex, ey = bx + ln * math.cos(a), by + ln * math.sin(a)
        col = ("#4f8a5b", "#5f9e69", "#3f7a4b")[i % 3]
        o.append(f'<g class="leaf" style="animation-delay:-{i * .5:.1f}s">'
                 f'<path d="M{bx},{by} Q{bx + ln * .4 * math.cos(a) - 6:.1f},{by + ln * .6 * math.sin(a):.1f} {ex:.1f},{ey:.1f}" '
                 f'fill="none" stroke="#3f7a4b" stroke-width="2.6"/>'
                 f'<g transform="translate({ex:.1f},{ey:.1f}) rotate({math.degrees(a):.0f})">'
                 f'<path d="M-2,0 C6,-16 30,-14 36,0 C30,14 6,16 -2,0 Z" fill="{col}"/>'
                 '<path d="M0,0 L32,0" stroke="#000" stroke-opacity=".18" stroke-width="1.2"/>'
                 '<path d="M12,-9 L15,-3 M22,-9 L24,-3 M12,9 L15,3 M22,9 L24,3" stroke="#fff" stroke-opacity=".25" stroke-width="1.2"/></g></g>')
    o.append(f'<path d="M128,478 h64 l-8,58 h-48 Z" fill="{t["pot"]}"/>'
             f'<rect x="123" y="471" width="74" height="11" rx="3" fill="{t["pot_rim"]}"/>')
    return o


def _desk_and_floor(t: dict, night: bool) -> list[str]:
    o = []
    for i in range(9):
        o.append(f'<ellipse cx="500" cy="520" rx="{278 - i * 30}" ry="{36 - i * 3.9:.1f}" fill="{t["rug1"] if i % 2 == 0 else t["rug2"]}"/>')
    o.append(f'<rect x="306" y="462" width="12" height="56" fill="{t["desk_edge"]}"/><rect x="681" y="462" width="12" height="56" fill="{t["desk_edge"]}"/>')
    o.append(f'<rect x="270" y="445" width="460" height="24" rx="6" fill="{t["desk"]}"/>'
             f'<rect x="270" y="463" width="460" height="6" rx="3" fill="{t["desk_edge"]}"/>')
    # notebooks and a rubber duck (for rubber-duck debugging)
    o.append('<rect x="286" y="433" width="66" height="12" rx="2" fill="#c8613f"/><rect x="286" y="440" width="66" height="2" fill="#fff" opacity=".3"/>'
             '<rect x="291" y="423" width="58" height="10" rx="2" fill="#4f6fa8"/><rect x="291" y="429" width="58" height="2" fill="#fff" opacity=".3"/>')
    o.append('<g class="duck"><ellipse cx="318" cy="414" rx="15" ry="9.5" fill="#f6cf3f"/>'
             '<path d="M305,410 q-6,-4 -4,-10 q5,3 9,6 Z" fill="#f6cf3f"/>'
             '<circle cx="327" cy="402" r="8" fill="#f6cf3f"/>'
             '<path d="M334,401 l8,2.5 l-8,2.5 Z" fill="#ef8a3b"/>'
             '<circle cx="329.5" cy="400" r="1.5" fill="#2a1c13"/>'
             '<path d="M312,413 q6,4 12,0" fill="none" stroke="#e2b52e" stroke-width="1.6" stroke-linecap="round"/></g>')
    # mug with steam
    o.append('<path d="M624,421 c-9,0 -9,14 0,14" fill="none" stroke="#4f8a5b" stroke-width="3"/>'
             '<rect x="624" y="417" width="22" height="28" rx="4" fill="#5f9e69"/>'
             '<path d="M629,426 c2,-3 6,-3 6,0 c0,-3 4,-3 6,0 c0,3 -6,7 -6,7 c0,0 -6,-4 -6,-7 Z" fill="#f4b6b0"/>')
    for cls, x in (("steam", 630), ("steam steam2", 639)):
        o.append(f'<path class="{cls}" d="M{x},410 q-4,-6 0,-11 q4,-5 0,-11" fill="none" stroke="{t["sub"]}" stroke-width="2" stroke-linecap="round"/>')
    # lamp
    if night:
        o.append('<circle class="glow" cx="686" cy="412" r="90" fill="url(#lampglow)"/>')
    o.append('<path d="M672,409 L700,409 L686,388 Z" fill="#c8613f"/><rect x="685" y="409" width="3" height="31" fill="#2a1c13"/>'
             '<ellipse cx="686.5" cy="442" rx="11" ry="3.5" fill="#2a1c13"/>')
    if night:
        o.append('<ellipse cx="686" cy="410" rx="11" ry="3" fill="#ffe7a3"/>')
    return o


DOG, DOG_LIGHT, DOG_EAR = "#c98d55", "#ecc99c", "#8a5a35"


def _dog(night: bool) -> list[str]:
    if night:  # curled up asleep on the rug
        return ['<g class="breathe"><ellipse cx="852" cy="526" rx="32" ry="15" fill="' + DOG + '"/>'
                '<ellipse cx="856" cy="531" rx="18" ry="7" fill="' + DOG_LIGHT + '"/>'
                '<path d="M882,528 C894,538 866,546 838,540" fill="none" stroke="' + DOG + '" stroke-width="7" stroke-linecap="round"/></g>'
                '<circle cx="830" cy="519" r="13" fill="' + DOG + '"/>'
                '<ellipse cx="819" cy="525" rx="7" ry="5" fill="' + DOG_LIGHT + '"/>'
                '<ellipse cx="814" cy="523" rx="2.6" ry="2" fill="#2a1c13"/>'
                '<path d="M823,518 q3,3 6,0" fill="none" stroke="#2a1c13" stroke-width="1.5" stroke-linecap="round"/>'
                '<path d="M832,508 C844,507 846,524 840,532 C834,530 832,520 831,510 Z" fill="' + DOG_EAR + '"/>'
                '<rect x="840" y="518" width="5" height="14" rx="2.5" fill="#d9583b" transform="rotate(-12 842 525)"/>'
                f'<text class="zz" x="846" y="500" font-family="{HAND}" font-size="13" font-weight="700" fill="#bcab9a">z</text>'
                f'<text class="zz zz2" x="846" y="500" font-family="{HAND}" font-size="10" font-weight="700" fill="#bcab9a">z</text>']
    return [f'<path class="tail wag" d="M872,520 C888,516 894,502 890,490" fill="none" stroke="{DOG}" stroke-width="7" stroke-linecap="round"/>',
            f'<ellipse cx="850" cy="514" rx="26" ry="21" fill="{DOG}"/>'
            f'<ellipse cx="850" cy="519" rx="14" ry="12" fill="{DOG_LIGHT}"/>'
            f'<rect x="836" y="516" width="10" height="16" rx="5" fill="{DOG}"/><rect x="854" y="516" width="10" height="16" rx="5" fill="{DOG}"/>'
            f'<ellipse cx="841" cy="531" rx="6.5" ry="3.5" fill="{DOG_LIGHT}"/><ellipse cx="859" cy="531" rx="6.5" ry="3.5" fill="{DOG_LIGHT}"/>'
            f'<circle cx="850" cy="482" r="16" fill="{DOG}"/>'
            f'<path d="M838,470 C826,470 822,488 828,498 C835,497 839,486 840,474 Z" fill="{DOG_EAR}"/>'
            f'<path d="M862,470 C874,470 878,488 872,498 C865,497 861,486 860,474 Z" fill="{DOG_EAR}"/>'
            f'<ellipse cx="850" cy="491" rx="9" ry="6.5" fill="{DOG_LIGHT}"/>'
            '<ellipse cx="852" cy="498" rx="2.8" ry="3.4" fill="#f08a8a"/>'
            '<ellipse cx="850" cy="487" rx="3.6" ry="2.6" fill="#2a1c13"/>'
            '<path d="M850,489.5 v3 M846,492 q4,3 8,0" fill="none" stroke="#2a1c13" stroke-width="1.4" stroke-linecap="round"/>'
            '<g class="eyes"><circle cx="843" cy="478" r="2.2" fill="#2a1c13"/><circle cx="857" cy="478" r="2.2" fill="#2a1c13"/></g>'
            '<path d="M836,499 Q850,505 864,499" fill="none" stroke="#d9583b" stroke-width="4" stroke-linecap="round"/>'
            '<circle cx="850" cy="505" r="2.8" fill="#f3c74b"/>']


def _character() -> list[str]:
    o = []
    # long hair behind the shoulders
    o.append(f'<g transform="translate(0,8)"><path d="M468,196 C462,152 492,140 514,141 C540,142 564,158 558,200 C557,236 566,268 576,296 '
             f'C552,304 532,294 526,270 L498,270 C492,294 472,304 448,296 C458,268 468,236 468,196 Z" fill="{HAIR}"/></g>')
    o.append(f'<rect x="500" y="240" width="24" height="34" rx="6" fill="{SKIN_SHADE}"/>')  # neck
    # hoodie body
    o.append(f'<path d="M462,272 C438,276 424,292 420,320 L414,430 C414,440 420,444 430,444 L596,444 '
             f'C606,444 610,440 610,430 L604,320 C600,292 586,276 562,272 Z" fill="{HOODIE}"/>')
    o.append(f'<path d="M588,284 C600,296 604,312 604,330 L610,430 C610,440 606,444 596,444 L584,444 Z" fill="{HOODIE_SHADE}" opacity=".7"/>')
    # hood folded round the neck + drawstrings
    o.append(f'<path d="M474,266 Q512,306 550,266" fill="none" stroke="{HOODIE_SHADE}" stroke-width="9" stroke-linecap="round"/>')
    o.append('<path d="M501,286 L499,322 M523,286 L525,320" stroke="#cbbfa6" stroke-width="2.4" stroke-linecap="round"/>'
             '<rect x="497" y="320" width="4" height="7" rx="1.5" fill="#b7aa90"/><rect x="523" y="318" width="4" height="7" rx="1.5" fill="#b7aa90"/>')
    # hair falling over the front of the shoulders
    o.append(f'<g transform="translate(0,8)"><path d="M476,212 C470,246 468,276 456,304 C474,302 486,286 490,262 C492,244 488,226 476,212 Z" fill="{HAIR}"/>'
             f'<path d="M548,212 C556,246 558,276 572,304 C552,302 540,286 536,262 C534,244 538,226 548,212 Z" fill="{HAIR}"/></g>')
    # head
    o.append('<g transform="translate(0,8)"><g class="head">')
    o.append(f'<ellipse cx="512" cy="200" rx="34" ry="40" fill="{SKIN}"/>')
    o.append(f'<ellipse cx="493" cy="219" rx="6" ry="3.4" fill="{BLUSH}" opacity=".45"/>'
             f'<ellipse cx="531" cy="219" rx="6" ry="3.4" fill="{BLUSH}" opacity=".45"/>')
    o.append('<g class="eyes"><ellipse cx="499" cy="206" rx="3.3" ry="4.2" fill="#2a1c13"/>'
             '<ellipse cx="525" cy="206" rx="3.3" ry="4.2" fill="#2a1c13"/>'
             '<circle cx="500.2" cy="204.6" r="1.1" fill="#fff"/><circle cx="526.2" cy="204.6" r="1.1" fill="#fff"/></g>')
    o.append(f'<path d="M491,192 Q499,187 507,191 M517,191 Q525,187 533,192" fill="none" stroke="{HAIR}" stroke-width="2.4" stroke-linecap="round"/>')
    o.append('<path d="M512,210 Q508.5,217 513,218.5" fill="none" stroke="#d9a58a" stroke-width="1.7" stroke-linecap="round"/>')
    o.append('<path d="M503,226 Q512,233 521,226" fill="none" stroke="#b5574a" stroke-width="2.2" stroke-linecap="round"/>')
    o.append(f'<path d="M476,214 C468,168 490,148 514,148 C542,148 560,168 550,214 C548,196 542,184 532,176 '
             f'C520,186 500,186 488,194 C482,200 478,206 476,214 Z" fill="{HAIR}"/>')
    o.append(f'<path d="M500,156 C514,152 530,155 540,164" fill="none" stroke="{HAIR_HI}" stroke-width="3" stroke-linecap="round" opacity=".8"/>')
    o.append('</g></g>')
    # crossed legs resting on the bench
    o.append(f'<path d="M424,447 C424,420 468,410 512,416 C558,410 604,420 606,447 Z" fill="{JEANS}"/>')
    o.append(f'<path d="M512,418 C530,428 552,434 586,436" fill="none" stroke="{JEANS_SHADE}" stroke-width="3" stroke-linecap="round"/>')
    # arms reaching to the keyboard
    for a in ("M440,300 C424,330 420,370 428,396 C436,410 460,418 486,416",
              "M586,300 C604,330 608,368 600,394 C594,406 574,414 552,413"):
        o.append(f'<path d="{a}" fill="none" stroke="{HOODIE_SHADE}" stroke-width="35" stroke-linecap="round"/>'
                 f'<path d="{a}" fill="none" stroke="{HOODIE_ARM}" stroke-width="31" stroke-linecap="round"/>')
    # laptop: keyboard, hands, lid (the screen faces her; we see the back of the lid)
    o.append('<path d="M462,428 L590,420 L602,431 L474,440 Z" fill="#8c9198"/>')
    o.append(f'<ellipse class="hand" cx="497" cy="423" rx="11" ry="6.5" fill="{SKIN}"/>')
    o.append(f'<ellipse class="hand hand2" cx="538" cy="420" rx="11" ry="6.5" fill="{SKIN}"/>')
    o.append('<path d="M530,344 L614,336 L607,423 L523,428 Z" fill="#6c7178"/>'
             '<path d="M530,344 L614,336 L613,343 L529,351 Z" fill="#7d838a"/>')
    o.append('<g transform="translate(570,382) rotate(-5)"><rect x="-15" y="-9" width="30" height="18" rx="5" fill="#f3c74b"/>'
             f'<text x="0" y="4.5" font-family="{SANS}" font-size="11" font-weight="700" text-anchor="middle" fill="#2a1c13">{{ }}</text></g>')
    o.append('<circle cx="590" cy="408" r="6" fill="#ef8a6b"/><path d="M550,404 l3,-6 l3,6 Z" fill="#7fd4d0"/>')
    return o


def room(data: dict, theme: str) -> str:
    t = THEMES[theme]
    night = theme == "dark"
    stats = calendar_stats(data["calendar"])
    name, subtitle, _ = identity(data)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
         f'aria-label="{escape(name)} coding on a laptop in a cosy room">',
         f"<style>{ROOM_CSS}</style>",
         '<defs>'
         f'<linearGradient id="shade" x1="0" y1="0" x2="1" y2="0"><stop offset=".55" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity="{t["shade_op"]}"/></linearGradient>'
         '<radialGradient id="lampglow"><stop offset="0" stop-color="#ffd98a" stop-opacity=".55"/><stop offset="1" stop-color="#ffd98a" stop-opacity="0"/></radialGradient>'
         '<radialGradient id="bulbglow"><stop offset="0" stop-color="#ffe2a0" stop-opacity=".7"/><stop offset="1" stop-color="#ffe2a0" stop-opacity="0"/></radialGradient>'
         f'<clipPath id="room"><rect width="{W}" height="{H}" rx="22"/></clipPath>'
         '</defs>',
         '<g clip-path="url(#room)">',
         f'<rect width="{W}" height="{FLOOR_Y}" fill="{t["wall"]}"/>']
    for x in range(56, W, 84):
        o.append(f'<rect x="{x}" y="0" width="2" height="{FLOOR_Y}" fill="{t["wall_line"]}"/>')
    o.append(f'<rect y="{FLOOR_Y}" width="{W}" height="{H - FLOOR_Y}" fill="{t["floor"]}"/>'
             f'<rect y="{FLOOR_Y}" width="{W}" height="14" fill="{t["floor_band"]}"/>')
    for x in range(128, W, 128):
        o.append(f'<rect x="{x}" y="{FLOOR_Y + 14}" width="2" height="{H - FLOOR_Y}" fill="{t["floor_line"]}"/>')

    o += _lights(night)
    o.append(f'<text x="26" y="44" font-family="{SERIF}" font-size="30" font-weight="700" fill="{t["ink"]}">{escape(name)}</text>')
    o.append(f'<text x="27" y="68" font-family="{SANS}" font-size="15" fill="{t["sub"]}">{escape(subtitle)}</text>')
    handle = f"@{USERNAME}"
    pw = 24 + len(handle) * 8.2
    o.append(f'<rect x="{W - 24 - pw:.0f}" y="22" width="{pw:.0f}" height="34" rx="17" fill="{t["pill"]}" stroke="{t["wall_line"]}"/>'
             f'<text x="{W - 24 - pw / 2:.0f}" y="44" font-family="{SANS}" font-size="14" font-weight="600" text-anchor="middle" fill="{t["ink"]}">{escape(handle)}</text>')

    o += _window(t, night, data.get("weather"))
    o += _frames(t, featured_repos(data))
    o += _shelves(t, data)
    o += _corkboard(t, stats)
    o += _floor_plant(t, stats)
    o += _desk_and_floor(t, night)
    o += _dog(night)
    o += _character()
    o.append(f'<rect width="{W}" height="{H}" fill="url(#shade)"/>')

    cap = "books = repos · plant = active days · notes = my past year · window = London on refresh day"
    cw = len(cap) * 6.3 + 36
    o.append(f'<rect x="{500 - cw / 2:.0f}" y="534" width="{cw:.0f}" height="26" rx="13" fill="{t["pill"]}" opacity=".92"/>'
             f'<text x="500" y="551.5" font-family="{SANS}" font-size="12" text-anchor="middle" fill="{t["sub"]}">{escape(cap)}</text>')
    o.append("</g></svg>")
    return "\n".join(o)


# ------------------------------------------------------------ the terminal --
TERM_CSS = """
.ln { animation: show .25s ease-out both; }
@keyframes show { from { opacity: 0; transform: translateY(5px); } to { opacity: 1; transform: none; } }
.cover { transform-box: fill-box; transform-origin: 100% 50%; }
@keyframes typing { from { transform: scaleX(1); } to { transform: scaleX(0); } }
.col { animation: pop .35s ease-out both; }
@keyframes pop { from { opacity: 0; } to { opacity: 1; } }
.bar { transform-box: fill-box; transform-origin: 0% 50%; animation: grow 1.1s cubic-bezier(.2,.8,.2,1) both; }
@keyframes grow { from { transform: scaleX(0); } to { transform: scaleX(1); } }
.cursor { animation: blinkc 1s steps(1) infinite; }
@keyframes blinkc { 50% { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { * { animation: none !important; } .cover { display: none; } }
"""
T = dict(bg="#1c1a21", chrome="#28242e", edge="#3a3443", text="#ece4d8", dim="#8e8597",
         green="#9bd18b", blue="#8cb8ff", yellow="#f3c74b", cyan="#7fd4d0", pink="#f4a3b5")
HEAT = ["#2a2730", "#0e4429", "#006d32", "#26a641", "#39d353"]


def terminal(data: dict) -> str:
    TW, FS, CW = 1000, 15, 9.0  # width, font size, approx. monospace character width
    X = 40
    name, subtitle, tagline = identity(data)
    stats = calendar_stats(data["calendar"])
    commits = recent_commits(data["repos"])
    langs = language_mix(data["repos"])
    body: list[str] = []
    clock = [0.4]  # animation time, seconds
    y = [76]

    def prompt_line(cmd: str, comment: str = "") -> None:
        start = clock[0]
        p = f'{USERNAME.lower()}@{LOCATION.lower()}'
        cx = X + (len(p) + 5) * CW
        n = len(cmd) + (len(comment) + 2 if comment else 0)
        dur = min(0.9, 0.028 * n)
        body.append(f'<g class="ln" style="animation-delay:{start:.2f}s">'
                    f'<text x="{X}" y="{y[0]}" font-family="{MONO}" font-size="{FS}">'
                    f'<tspan fill="{T["green"]}">{escape(p)}</tspan><tspan fill="{T["blue"]}"> ~ </tspan>'
                    f'<tspan fill="{T["dim"]}">$ </tspan><tspan fill="{T["text"]}">{escape(cmd)}</tspan>'
                    + (f'<tspan fill="{T["dim"]}">  {escape(comment)}</tspan>' if comment else "") + '</text>'
                    f'<rect class="cover" x="{cx - 1:.1f}" y="{y[0] - 15}" width="{n * CW + 8:.1f}" height="21" fill="{T["bg"]}" '
                    f'style="animation: typing {dur:.2f}s steps({n}) {start + .15:.2f}s both"/></g>')
        clock[0] += 0.15 + dur + 0.2
        y[0] += 28

    def out(svg: str, gap: float = 0.08, step: int = 24) -> None:
        body.append(f'<g class="ln" style="animation-delay:{clock[0]:.2f}s">{svg}</g>')
        clock[0] += gap
        y[0] += step

    # whoami
    prompt_line("whoami")
    out(f'<text x="{X}" y="{y[0]}" font-family="{MONO}" font-size="{FS}" fill="{T["text"]}" font-weight="700">'
        f'{escape(name)}<tspan fill="{T["dim"]}" font-weight="400">  ·  {escape(subtitle)}</tspan></text>')
    for line in _wrap(tagline, 96, 3):
        out(f'<text x="{X}" y="{y[0]}" font-family="{MONO}" font-size="{FS}" fill="{T["dim"]}">{escape(line)}</text>')
    y[0] += 18

    # recent commits
    if commits:
        prompt_line("git log --oneline", "# latest commits across my repos")
        width = max(len(_title(c["repo"])) for c in commits)
        for c in commits:
            msg = c["msg"] if len(c["msg"]) <= 54 else c["msg"][:53] + "…"
            rx = X + 9 * CW
            mx = rx + (width + 2) * CW
            out(f'<text x="{X}" y="{y[0]}" font-family="{MONO}" font-size="{FS}" fill="{T["yellow"]}">{c["sha"]}</text>'
                f'<text x="{rx:.1f}" y="{y[0]}" font-family="{MONO}" font-size="{FS}" fill="{T["cyan"]}">{escape(_title(c["repo"]))}</text>'
                f'<text x="{mx:.1f}" y="{y[0]}" font-family="{MONO}" font-size="{FS}" fill="{T["text"]}">{escape(msg)}</text>'
                f'<text x="{TW - X}" y="{y[0]}" font-family="{MONO}" font-size="{FS - 1}" text-anchor="end" fill="{T["dim"]}">{_when(c["date"])}</text>',
                gap=0.12)
        y[0] += 18

    # contribution calendar
    if data["calendar"]:
        prompt_line("git calendar --past-year")
        cal = data["calendar"][-371:]
        first = dt.date.fromisoformat(cal[0][0])
        offset = (first.weekday() + 1) % 7  # weeks start on Sunday, like GitHub
        nonzero = sorted(c for _, c in cal if c)
        q = [nonzero[int(len(nonzero) * f)] if nonzero else 1 for f in (.25, .5, .75)]
        gy = y[0] + 2
        cols: dict[int, list[str]] = {}
        months = []
        for i, (d, c) in enumerate(cal):
            k = i + offset
            col, row = k // 7, k % 7
            lvl = 0 if not c else 1 if c <= q[0] else 2 if c <= q[1] else 3 if c <= q[2] else 4
            cols.setdefault(col, []).append(
                f'<rect x="{X + col * 14}" y="{gy + row * 14}" width="11" height="11" rx="2.5" fill="{HEAT[lvl]}"/>')
            if d.endswith("-01") and col <= max(len(cal) + offset - 1, 0) // 7 - 2:
                months.append((col, dt.date.fromisoformat(d).strftime("%b")))
        start = clock[0]
        for col, rects in cols.items():
            body.append(f'<g class="col" style="animation-delay:{start + col * 0.018:.2f}s">{"".join(rects)}</g>')
        for col, label in months:
                body.append(f'<text class="ln" style="animation-delay:{start:.2f}s" x="{X + col * 14}" y="{gy - 6}" '
                            f'font-family="{MONO}" font-size="11" fill="{T["dim"]}">{label}</text>')
        sx = X + (max(cols) + 1) * 14 + 30
        body.append(f'<g class="ln" style="animation-delay:{start + 1.0:.2f}s">'
                    f'<text x="{sx}" y="{gy + 30}" font-family="{SANS}" font-size="34" font-weight="700" fill="{T["green"]}">{stats["total"]}</text>'
                    f'<text x="{sx}" y="{gy + 50}" font-family="{SANS}" font-size="13" fill="{T["dim"]}">contributions</text>'
                    f'<text x="{sx}" y="{gy + 74}" font-family="{SANS}" font-size="13" fill="{T["text"]}">{stats["active"]} active days</text>'
                    f'<text x="{sx}" y="{gy + 94}" font-family="{SANS}" font-size="13" fill="{T["text"]}">best streak: {stats["best"]} days</text></g>')
        clock[0] = start + 1.3
        y[0] = gy + 7 * 14 + 40

    # languages
    if langs:
        prompt_line("cat languages.txt", "# share of each language across my repos")
        bx, bw = X, TW - 2 * X
        segs, x = [], bx
        for lang, share in langs:
            w = bw * share
            segs.append(f'<rect x="{x:.1f}" y="{y[0] - 12}" width="{w:.1f}" height="12" fill="{LANG.get(lang, LANG[None])}"/>')
            x += w
        body.append(f'<defs><clipPath id="barclip"><rect x="{bx}" y="{y[0] - 12}" width="{bw}" height="12" rx="6"/></clipPath></defs>'
                    f'<g clip-path="url(#barclip)"><g class="bar" style="animation-delay:{clock[0]:.2f}s">{"".join(segs)}</g></g>')
        clock[0] += 0.6
        y[0] += 26
        labels, x = [], bx
        for lang, share in langs:
            label = f"{lang} {share * 100:.0f}%"
            labels.append(f'<circle cx="{x + 5}" cy="{y[0] - 5}" r="5" fill="{LANG.get(lang, LANG[None])}"/>'
                          f'<text x="{x + 16}" y="{y[0]}" font-family="{MONO}" font-size="14" fill="{T["text"]}">{escape(label)}</text>')
            x += 16 + len(label) * 8.4 + 26
        out("".join(labels))
        y[0] += 18

    # idle prompt with a blinking cursor
    p = f'{USERNAME.lower()}@{LOCATION.lower()}'
    cx = X + (len(p) + 5) * CW
    out(f'<text x="{X}" y="{y[0]}" font-family="{MONO}" font-size="{FS}"><tspan fill="{T["green"]}">{escape(p)}</tspan>'
        f'<tspan fill="{T["blue"]}"> ~ </tspan><tspan fill="{T["dim"]}">$ </tspan></text>'
        f'<rect class="cursor" x="{cx:.1f}" y="{y[0] - 14}" width="9" height="18" fill="{T["text"]}"/>')
    TH = y[0] + 8

    head = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {TW} {TH}" width="{TW}" height="{TH}" role="img" '
            f'aria-label="A terminal showing {escape(name)}\'s latest commits, contribution calendar and languages">',
            f"<style>{TERM_CSS}</style>",
            f'<rect x="1" y="1" width="{TW - 2}" height="{TH - 2}" rx="16" fill="{T["bg"]}" stroke="{T["edge"]}" stroke-width="2"/>',
            f'<path d="M1,17 a16,16 0 0 1 16,-16 H{TW - 17} a16,16 0 0 1 16,16 V40 H1 Z" fill="{T["chrome"]}"/>',
            '<circle cx="26" cy="21" r="6.5" fill="#ff5f57"/><circle cx="48" cy="21" r="6.5" fill="#febc2e"/><circle cx="70" cy="21" r="6.5" fill="#28c840"/>',
            f'<text x="{TW / 2}" y="26" font-family="{MONO}" font-size="13" text-anchor="middle" fill="{T["dim"]}">'
            f'{escape(USERNAME.lower())} — zsh — refreshed {_when(dt.date.today().isoformat())}</text>']
    return "\n".join(head + body + ["</svg>"])


# ------------------------------------------------------- framed repo cards --
def frame_card(idx: int, repo: dict, theme: str, pinned: bool = False) -> str:
    t = THEMES[theme]
    CW_, CH = 400, 300
    fill = (t["f1"], t["f2"], t["f3"])[(idx - 1) % 3]
    title = _title(repo["name"])
    size = min(24, 222 / (0.62 * len(title)))
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {CW_} {CH}" width="{CW_}" height="{CH}">',
         f'<rect width="{CW_}" height="{CH}" rx="18" fill="{t["card_bg"]}"/>',
         f'<rect x="22" y="22" width="{CW_ - 44}" height="{CH - 44}" fill="{fill}" stroke="{t["frame"]}" stroke-width="9"/>',
         f'<rect x="42" y="42" width="70" height="90" rx="4" fill="#ffffff" opacity=".45"/>',
         art(_art_kind(repo), 44, 44, 1.1),
         f'<text x="128" y="64" font-family="{SANS}" font-size="12" letter-spacing="2.5" fill="#6b5847">'
         f'{"PINNED" if pinned else "FORK" if repo["fork"] else "PROJECT"} · {idx:02d}</text>',
         f'<text x="128" y="96" font-family="{SERIF}" font-size="{size:.1f}" font-weight="700" fill="#2a1c13">{escape(title)}</text>']
    updated = (repo["recent"][0]["date"] if repo.get("recent") else repo.get("pushed"))
    if repo.get("parent"):
        sub = f'forked from {repo["parent"].split("/")[0]}'
    else:
        when = ""
        if updated:
            d = dt.date.fromisoformat(updated[:10])
            when = f"updated {d.day} {d:%b}" if d.year == dt.date.today().year else f"updated {d:%b %Y}"
        parts = [p for p in ((repo["name"] if title != repo["name"] else ""), when) if p]
        sub = " · ".join(parts)
        if len(sub) > 34 and len(parts) == 2:
            sub = parts[0]
    if sub:
        sub = sub if len(sub) <= 34 else sub[:33] + "…"
        o.append(f'<text x="128" y="120" font-family="{SANS}" font-size="13" fill="#6b5847">{escape(sub)}</text>')
    for i, line in enumerate(_wrap(_description(repo), 42, 4)):
        o.append(f'<text x="44" y="{160 + i * 21}" font-family="{SANS}" font-size="14.5" fill="#3d2c20">{escape(line)}</text>')
    langs = sorted((repo.get("languages") or ({repo["language"]: 1} if repo.get("language") else {})).items(),
                   key=lambda kv: -kv[1])
    tot = sum(v for _, v in langs) or 1
    x = 44
    if langs:
        o.append('<defs><clipPath id="lb"><rect x="44" y="240" width="312" height="7" rx="3.5"/></clipPath></defs><g clip-path="url(#lb)">'
                 '<rect x="44" y="240" width="312" height="7" fill="#000" opacity=".08"/>')
    for lang, v in langs:
        w = 312 * v / tot
        o.append(f'<rect x="{x:.1f}" y="240" width="{w:.1f}" height="7" fill="{LANG.get(lang, LANG[None])}"/>')
        x += w
    if langs:
        o.append('</g>')
    x = 44
    for lang, v in langs[:2]:
        label = f"{lang} {100 * v / tot:.0f}%"
        o.append(f'<circle cx="{x + 5}" cy="{263}" r="5" fill="{LANG.get(lang, LANG[None])}"/>'
                 f'<text x="{x + 15}" y="268" font-family="{SANS}" font-size="13" fill="#3d2c20">{escape(label)}</text>')
        x += 15 + len(label) * 7 + 14
    extras = []
    if repo.get("commits"):
        extras.append(f'{repo["commits"]} commits')
    if repo.get("stars"):
        extras.append(f'★ {repo["stars"]}')
    if repo.get("forks"):
        extras.append(f'⑂ {repo["forks"]}')
    if extras:
        o.append(f'<text x="356" y="268" font-family="{SANS}" font-size="13" font-weight="600" text-anchor="end" fill="#3d2c20">'
                 f'{escape(" · ".join(extras))}</text>')
    o.append("</svg>")
    return "\n".join(o)


# ------------------------------------------------------------------ README --
START, END = "<!-- room:start -->", "<!-- room:end -->"


def readme_block(data: dict) -> str:
    name, subtitle, _ = identity(data)
    lines = [START, "<!-- Written by scripts/generate_room.py: edits inside this block are overwritten. -->",
             "<picture>",
             '  <source media="(prefers-color-scheme: dark)" srcset="assets/room-dark.svg" />',
             f'  <img src="assets/room-light.svg" width="100%" alt="{escape(name)}, {escape(subtitle)}, coding on a laptop '
             'in a cosy room. The picture frames on the wall are her projects and the books on the shelf are her repositories." />',
             "</picture>", "",
             f'<img src="assets/terminal.svg" width="100%" alt="A terminal typing out {escape(name)}\'s latest commits, '
             'contribution calendar and languages." />', ""]
    for i, repo in enumerate(ordered_repos(data), 1):
        alt = f"{_title(repo['name'])}: {_description(repo)}"
        lines += [f'<a href="https://github.com/{USERNAME}/{repo["name"]}"><picture>',
                  f'  <source media="(prefers-color-scheme: dark)" srcset="assets/frame-{i}-dark.svg" />',
                  f'  <img src="assets/frame-{i}-light.svg" width="32%" alt="{escape(alt, {chr(34): "&quot;"})}" />',
                  "</picture></a>"]
    lines.append(END)
    return "\n".join(lines)


def update_readme(data: dict) -> None:
    text = README.read_text(encoding="utf-8") if README.exists() else ""
    block = readme_block(data)
    if START in text and END in text:
        head, rest = text.split(START, 1)
        text = head + block + rest.split(END, 1)[1]
    else:
        text = block + "\n\n" + text
    README.write_text(text, encoding="utf-8", newline="\n")


# -------------------------------------------------------------------- main --
def main() -> None:
    data = sample_data() if "--offline" in sys.argv else fetch_live()
    REPOS.update({r["name"]: r for r in data["repos"]})
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    repos = ordered_repos(data)
    pinned = set(data.get("pinned", []))
    for theme in THEMES:
        (OUT_DIR / f"room-{theme}.svg").write_text(room(data, theme), encoding="utf-8")
        for i, repo in enumerate(repos, 1):
            (OUT_DIR / f"frame-{i}-{theme}.svg").write_text(frame_card(i, repo, theme, repo["name"] in pinned), encoding="utf-8")
    for old in OUT_DIR.glob("frame-*.svg"):  # cards for repos that are gone
        m = re.match(r"frame-(\d+)-", old.name)
        if m and int(m.group(1)) > len(repos):
            old.unlink()
    (OUT_DIR / "terminal.svg").write_text(terminal(data), encoding="utf-8")
    print(f"Wrote SVGs to {OUT_DIR}")
    if "--offline" not in sys.argv:
        update_readme(data)
        print(f"Updated {README.name}")


if __name__ == "__main__":
    main()
