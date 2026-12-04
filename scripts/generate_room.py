#!/usr/bin/env python3
"""Generate a cosy animated "room" for a GitHub profile README.

The room is drawn from live GitHub data:
  * picture frames on the wall  = featured repositories
  * books on the top shelf      = your own repositories (colour = language,
                                  height = stars); the trophy counts all stars
  * books on the lower shelf    = forks
  * the plant                   = grows a leaf for every few active days
                                  in the last 30
  * the envelope badge          = followers
  * the clock                   = the time of the last refresh (UTC)

It writes a daytime (light) and night-time (dark) room, one framed card per
featured repo, and rewrites the block between the room markers in README.md.
Standard library only, so the Action needs no installs.

Where the text comes from (GitHub first, the settings below only fill gaps):
  * frames / cards  = your pinned repositories, else FEATURED below
  * descriptions    = each repo's GitHub "About" description, else OVERRIDES
  * tagline         = your GitHub bio, else TAGLINE
  * location        = your GitHub location, else LOCATION

Usage:
    python scripts/generate_room.py            # live data from GitHub
    python scripts/generate_room.py --offline  # sample data, for previews
Set GITHUB_TOKEN to raise rate limits and enable the contribution calendar.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import random
import sys
import textwrap
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

# ---------------------------------------------------------------- settings --
USERNAME = "IoanaPreda"
DISPLAY_NAME = "Ioana Preda"   # set to None to use the name on your GitHub profile
ROLE = "Data scientist"
LOCATION = "London"            # used when your GitHub profile has no location
TAGLINE = ("Data scientist turning clinical lab data into pipelines people can trust. "
           "Sports analytics and ESP32 tinkering on the side.")  # used when you have no GitHub bio
FEATURED = ["credible-passer", "runners-injury", "plant-watering-system"]  # used when nothing is pinned
README = Path(__file__).resolve().parent.parent / "README.md"
# Optional per-repo extras: a nicer "title", and a "description" used only
# while the repo has no description on GitHub.
OVERRIDES = {
    "credible-passer": {
        "description": "Rates passers in women's football by completion above expectation, with honest uncertainty on every rating.",
    },
    "runners-injury": {
        "title": "RunSignal",
        "description": "Injury-risk analytics for runners: wearable, wellness and food-photo data in, a daily readiness score out.",
    },
    "plant-watering-system": {
        "description": "ESP32 firmware and an Android app for remote soil-moisture monitoring and pump control over MQTT.",
    },
}
OUT_DIR = Path(__file__).resolve().parent.parent / "assets"

LANG = {
    "Python": "#3572A5", "Jupyter Notebook": "#DA5B0B", "C++": "#f34b7d",
    "C": "#555555", "Kotlin": "#A97BFF", "JavaScript": "#e8c84a",
    "TypeScript": "#3178c6", "HTML": "#e34c26", "CSS": "#663399",
    "R": "#198CE7", "Swift": "#F05138", "Shell": "#89e051", "Ruby": "#701516",
    "Java": "#b07219", "Go": "#00ADD8", "Rust": "#dea584", None: "#9a8f84",
}

# Daytime and night-time palettes for the room.
THEMES = {
    "light": dict(
        wall="#f0e6d8", wall_line="#e6d9c6", shade_op=0.07,
        floor="#d3b693", floor_band="#c4a47f", floor_line="#bf9f7b",
        ink="#2a1c13", sub="#6b5847", pill="#fffaf2",
        sky_top="#a9cdea", sky_bottom="#f4e2c4", hill="#9cc086", hill2="#86b06f",
        window="#ffffff", window_edge="#e2d4c2",
        frame="#3a2a1f", f1="#f8e6c8", f2="#dce9df", f3="#e3dff5",
        clock="#ffffff", shelf="#835c41", desk="#835c41", desk_edge="#6a4931",
        rug1="#e3a07c", rug2="#eebd9f", glow=0.0,
        card_bg="#f7f0e6",
    ),
    "dark": dict(
        wall="#2b2433", wall_line="#342c3e", shade_op=0.18,
        floor="#4a3a30", floor_band="#3e3028", floor_line="#3a2c24",
        ink="#f3e9dc", sub="#bcab9a", pill="#3a3142",
        sky_top="#0f1b36", sky_bottom="#34416a", hill="#26402f", hill2="#203828",
        window="#e3d8cb", window_edge="#4a4052",
        frame="#17110d", f1="#d9c3a0", f2="#b9c9bd", f3="#c2bcd9",
        clock="#e9e0d3", shelf="#5e4130", desk="#5e4130", desk_edge="#4a3224",
        rug1="#8d5a44", rug2="#a06a52", glow=0.55,
        card_bg="#2f2838",
    ),
}
# The character: fair skin, dark brown hair, cream hoodie, round glasses.
SKIN, SKIN_SHADE, BLUSH = "#f8dcc8", "#ecc3a9", "#f0a493"
HAIR, HAIR_HI = "#43281a", "#6a3f2a"
HOODIE, HOODIE_SHADE, HOODIE_ARM = "#eee5d3", "#d9cdb5", "#e4d9c3"
JEANS, JEANS_SHADE = "#5a6c86", "#4a5a72"

SERIF = "Georgia, 'Iowan Old Style', 'Palatino Linotype', 'DejaVu Serif', serif"
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"


# -------------------------------------------------------------- data fetch --
def _get(url: str, token: str | None, data: bytes | None = None):
    req = urllib.request.Request(url, data=data)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "profile-room")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def fetch_live() -> dict:
    token = os.environ.get("GITHUB_TOKEN")
    api = "https://api.github.com"
    user = json.loads(_get(f"{api}/users/{USERNAME}", token))
    repos = json.loads(_get(f"{api}/users/{USERNAME}/repos?per_page=100&type=owner", token))
    repos = [r for r in repos if r["name"] != USERNAME and not r.get("archived")]

    days, pinned = None, []
    if token:  # contribution calendar + pinned repos via GraphQL
        q = {"query": "query($l:String!){user(login:$l){"
                      "pinnedItems(first:6,types:REPOSITORY){nodes{... on Repository{name owner{login}}}}"
                      "contributionsCollection{contributionCalendar{weeks{contributionDays{contributionCount}}}}}}",
             "variables": {"l": USERNAME}}
        try:
            res = json.loads(_get("https://api.github.com/graphql", token, json.dumps(q).encode()))
            if res.get("errors"):
                print("GraphQL errors:", res["errors"], file=sys.stderr)
            u = res["data"]["user"]
            weeks = u["contributionsCollection"]["contributionCalendar"]["weeks"]
            days = [d["contributionCount"] for w in weeks for d in w["contributionDays"]][-30:]
            pinned = [n["name"] for n in u["pinnedItems"]["nodes"]
                      if n and n["owner"]["login"].lower() == USERNAME.lower()]
        except Exception as e:
            print("GraphQL unavailable:", e, file=sys.stderr)
    if days is None:
        days = [0] * 30
        try:
            events = json.loads(_get(f"{api}/users/{USERNAME}/events/public?per_page=100", token))
            today = dt.date.today()
            for ev in events:
                d = dt.date.fromisoformat(ev["created_at"][:10])
                i = 29 - (today - d).days
                if 0 <= i < 30:
                    days[i] += 1
        except Exception as e:
            print("Events unavailable:", e, file=sys.stderr)

    return dict(
        name=user.get("name"), bio=(user.get("bio") or "").strip(),
        location=(user.get("location") or "").strip(),
        followers=user.get("followers", 0), pinned=pinned,
        repos=[dict(name=r["name"], stars=r["stargazers_count"], forks=r["forks_count"],
                    language=r["language"], description=r["description"] or "", fork=r["fork"])
               for r in repos],
        days=days,
    )


def sample_data() -> dict:
    rnd = random.Random(7)
    return dict(
        name=None, bio="", location="", followers=12, pinned=[],
        repos=[
            dict(name="credible-passer", stars=3, forks=0, language="Python", description="", fork=False),
            dict(name="runners-injury", stars=2, forks=1, language="Python", description="", fork=False),
            dict(name="plant-watering-system", stars=1, forks=0, language="C++", description="", fork=False),
            dict(name="notebooks", stars=0, forks=0, language="Jupyter Notebook", description="", fork=False),
            dict(name="javascript-exercises", stars=0, forks=0, language="JavaScript", description="", fork=True),
            dict(name="css-exercises", stars=0, forks=0, language="CSS", description="", fork=True),
        ],
        days=[rnd.choice([0, 0, 1, 2, 3, 5, 8, 4, 6, 11]) for _ in range(30)],
    )


# ----------------------------------------------------------------- helpers --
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


def _title(name: str) -> str:
    return OVERRIDES.get(name, {}).get("title", name)


def _description(repo: dict) -> str:
    return (repo.get("description") or OVERRIDES.get(repo["name"], {}).get("description")
            or "No description yet.")


def _frame_lines(title: str) -> list[str]:
    """Break a repo title into at most 3 short lines for a small wall frame."""
    parts = [p for p in title.replace("_", "-").split("-") if p]
    if len(parts) == 1 and len(title) > 9:  # CamelCase or one long word
        cut = next((i for i in range(len(title) - 1, 0, -1) if title[i].isupper() and i <= 9), 9)
        parts = [title[:cut], title[cut:]]
        return [parts[0] + ("-" if not title[cut].isupper() else ""), parts[1]][:3]
    lines: list[str] = []
    for i, part in enumerate(parts):
        piece = part + ("-" if i < len(parts) - 1 else "")
        if lines and len(lines[-1]) + len(piece) <= 9:
            lines[-1] += piece
        else:
            lines.append(piece)
    if len(lines) > 3:
        lines = lines[:3]
        lines[-1] = lines[-1].rstrip("-") + "…"
    return lines


def featured_repos(data: dict) -> list[dict]:
    """Pinned repos first, then FEATURED, then the most starred of the rest."""
    by_name = {r["name"]: r for r in data["repos"]}
    names = [n for n in data.get("pinned", []) if n in by_name]
    if not names:
        names = [n for n in FEATURED if n in by_name]
    rest = sorted((r for r in data["repos"] if not r["fork"] and r["name"] not in names),
                  key=lambda r: (-r["stars"], r["name"]))
    names += [r["name"] for r in rest]
    return [by_name[n] for n in names[:3]]


def identity(data: dict) -> tuple[str, str, str]:
    name = DISPLAY_NAME or data.get("name") or USERNAME
    subtitle = " · ".join(p for p in (ROLE, data.get("location") or LOCATION) if p)
    return name, subtitle, data.get("bio") or TAGLINE


# ---------------------------------------------------------------- the room --
W, H = 1000, 570
FLOOR_Y = 422
CSS = """
.cloud { animation: drift 38s linear infinite; }
.cloud2 { animation: drift 52s linear infinite; animation-delay: -20s; }
@keyframes drift { from { transform: translateX(-120px); } to { transform: translateX(240px); } }
.star { animation: twinkle 3s ease-in-out infinite alternate; }
@keyframes twinkle { from { opacity: .25; } to { opacity: 1; } }
.mh { transform-origin: 614px 87px; animation: spin 60s linear infinite; }
.hh { transform-origin: 614px 87px; animation: spin 3600s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.leaf { transform-box: fill-box; transform-origin: 50% 100%; animation: sway 3.4s ease-in-out infinite alternate; }
@keyframes sway { from { transform: rotate(-4deg); } to { transform: rotate(4deg); } }
.eyes { transform-box: fill-box; transform-origin: center; animation: blink 5.5s infinite; }
@keyframes blink { 0%, 93%, 100% { transform: scaleY(1); } 95% { transform: scaleY(.1); } }
.head { animation: nod 4s ease-in-out infinite alternate; }
@keyframes nod { from { transform: translateY(0); } to { transform: translateY(1.6px); } }
.hand { animation: type .32s ease-in-out infinite alternate; }
.hand2 { animation-delay: -.16s; }
@keyframes type { from { transform: translateY(0); } to { transform: translateY(-2px); } }
.tail { transform-box: fill-box; transform-origin: 0% 100%; animation: swish 2.4s ease-in-out infinite alternate; }
@keyframes swish { from { transform: rotate(-10deg); } to { transform: rotate(12deg); } }
.steam { animation: steam 3.2s ease-in-out infinite; }
.steam2 { animation-delay: -1.6s; }
@keyframes steam { 0% { transform: translateY(4px); opacity: 0; } 40% { opacity: .7; } 100% { transform: translateY(-12px); opacity: 0; } }
.glow { animation: flicker 5s ease-in-out infinite alternate; }
@keyframes flicker { from { opacity: .85; } to { opacity: 1; } }
@media (prefers-reduced-motion: reduce) { * { animation: none !important; } }
"""


def _window(t: dict, night: bool) -> list[str]:
    o = []
    outer = "M70,318 V175 A96,96 0 0 1 262,175 V318 Z"
    inner = "M81,307 V175 A85,85 0 0 1 251,175 V307 Z"
    o.append(f'<clipPath id="pane"><path d="{inner}"/></clipPath>')
    o.append(f'<path d="{outer}" fill="{t["window"]}" stroke="{t["window_edge"]}" stroke-width="3"/>')
    o.append('<g clip-path="url(#pane)">')
    o.append(f'<path d="{inner}" fill="url(#sky)"/>')
    if night:
        rnd = random.Random(3)
        for _ in range(16):
            o.append(f'<circle class="star" style="animation-delay:-{rnd.uniform(0, 3):.1f}s" '
                     f'cx="{rnd.uniform(86, 246):.0f}" cy="{rnd.uniform(95, 245):.0f}" r="{rnd.uniform(.8, 1.8):.1f}" fill="#fff7d6"/>')
        o.append('<circle cx="206" cy="150" r="19" fill="#f6efd2"/><circle cx="216" cy="143" r="17" fill="url(#sky)"/>')
    else:
        o.append('<circle cx="206" cy="160" r="23" fill="#f6d27a"/>')
        for cls, x, y, s in (("cloud", 60, 128, 1.0), ("cloud2", 20, 190, 0.75)):
            o.append(f'<g class="{cls}"><g transform="translate({x},{y}) scale({s})" fill="#ffffff" opacity=".85">'
                     '<ellipse cx="0" cy="0" rx="22" ry="9"/><ellipse cx="12" cy="-7" rx="13" ry="10"/>'
                     '<ellipse cx="-9" cy="-4" rx="10" ry="8"/></g></g>')
    o.append(f'<ellipse cx="110" cy="330" rx="120" ry="58" fill="{t["hill2"]}"/>')
    o.append(f'<ellipse cx="200" cy="335" rx="130" ry="62" fill="{t["hill"]}"/>')
    o.append('</g>')
    o.append(f'<rect x="163" y="90" width="6" height="217" fill="{t["window"]}"/>')
    o.append(f'<rect x="81" y="213" width="170" height="6" fill="{t["window"]}"/>')
    return o


def _frames(t: dict, repos: list[dict]) -> list[str]:
    o = []
    slots = [(310, 70, 69, 91, t["f1"]), (395, 88, 90, 89, t["f2"]), (500, 75, 68, 93, t["f3"])]
    for (x, y, w, h, fill), repo in zip(slots, repos):
        lines = _frame_lines(_title(repo["name"]))
        size = min(12.5, 66 / (0.64 * max(len(l) for l in lines)))
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{t["frame"]}" stroke-width="5.5"/>')
        cy = y + h / 2 - (len(lines) - 1) * 7.5 + 4
        for i, line in enumerate(lines):
            o.append(f'<text x="{x + w / 2:.1f}" y="{cy + i * 15:.1f}" font-family="{SERIF}" font-size="{size:.1f}" '
                     f'font-weight="700" text-anchor="middle" fill="#2a1c13">{escape(line)}</text>')
    return o


def _clock(t: dict, now: dt.datetime) -> list[str]:
    cx, cy = 614, 87
    hour_a = (now.hour % 12 + now.minute / 60) * 30
    min_a = now.minute * 6
    o = [f'<circle cx="{cx}" cy="{cy}" r="29" fill="{t["clock"]}" stroke="#2a1c13" stroke-width="4.5"/>']
    for a in range(0, 360, 90):
        r = math.radians(a)
        o.append(f'<circle cx="{cx + 22 * math.sin(r):.1f}" cy="{cy - 22 * math.cos(r):.1f}" r="1.6" fill="#2a1c13"/>')
    o.append(f'<g class="hh"><line x1="{cx}" y1="{cy}" x2="{cx}" y2="{cy - 13}" stroke="#2a1c13" stroke-width="3.6" '
             f'stroke-linecap="round" transform="rotate({hour_a:.0f} {cx} {cy})"/></g>')
    o.append(f'<g class="mh"><line x1="{cx}" y1="{cy}" x2="{cx}" y2="{cy - 20}" stroke="#2a1c13" stroke-width="2.6" '
             f'stroke-linecap="round" transform="rotate({min_a:.0f} {cx} {cy})"/></g>')
    o.append(f'<circle cx="{cx}" cy="{cy}" r="2.6" fill="#c8613f"/>')
    return o


def _book(x: float, base: float, w: float, h: float, col: str, tilt: float = 0) -> str:
    tr = f' transform="rotate({tilt} {x + w:.1f} {base})"' if tilt else ""
    return (f'<g{tr}><rect x="{x:.1f}" y="{base - h:.1f}" width="{w:.1f}" height="{h:.1f}" rx="2" fill="{col}"/>'
            f'<rect x="{x:.1f}" y="{base - h + 6:.1f}" width="{w:.1f}" height="2" fill="#fff" opacity=".35"/>'
            f'<rect x="{x:.1f}" y="{base - 9:.1f}" width="{w:.1f}" height="2" fill="#fff" opacity=".25"/></g>')


def _shelves(t: dict, data: dict) -> list[str]:
    o = []
    for y in (173, 254):
        o.append(f'<rect x="680" y="{y}" width="240" height="10" rx="3" fill="{t["shelf"]}"/>'
                 f'<rect x="684" y="{y + 10}" width="232" height="3" fill="#000" opacity=".12"/>')
    own = sorted((r for r in data["repos"] if not r["fork"]), key=lambda r: (-r["stars"], r["name"]))[:7]
    forks = sorted((r for r in data["repos"] if r["fork"]), key=lambda r: r["name"])[:6]
    x = 692
    for r in own:
        h = min(58, 38 + 9 * math.log1p(r["stars"]))
        o.append(_book(x, 173, 19, h, LANG.get(r["language"], LANG[None])))
        x += 23
    # trophy = all stars
    stars = sum(r["stars"] for r in data["repos"])
    o.append('<g fill="#d9b54a"><path d="M871,140 h26 v6 c0,10 -6,16 -13,16 c-7,0 -13,-6 -13,-16 Z"/>'
             '<path d="M871,143 c-8,0 -8,10 1,11" fill="none" stroke="#d9b54a" stroke-width="2.4"/>'
             '<path d="M897,143 c8,0 8,10 -1,11" fill="none" stroke="#d9b54a" stroke-width="2.4"/>'
             '<rect x="882" y="161" width="4" height="7"/><rect x="876" y="167" width="16" height="6" rx="1.5" fill="#2a1c13"/></g>')
    o.append(f'<text x="884" y="197" font-family="{SANS}" font-size="11" text-anchor="middle" fill="{t["sub"]}">★ {stars}</text>')
    # plant = active days in the last 30
    active = sum(1 for d in data["days"] if d)
    n = 3 + min(6, active // 3)
    for i in range(n):
        a = -62 + 124 * i / max(n - 1, 1)
        ln = 15 - abs(a) / 12
        o.append(f'<g transform="translate(702,238) rotate({a:.0f})"><ellipse class="leaf" style="animation-delay:-{i * .4:.1f}s" '
                 f'cx="0" cy="{-ln:.1f}" rx="4.6" ry="{ln:.1f}" fill="{"#4f8a5b" if i % 2 else "#5f9e69"}"/></g>')
    o.append('<path d="M691,236 h22 l-3,18 h-16 Z" fill="#c8613f"/><rect x="689" y="233" width="26" height="5" rx="1.5" fill="#b4532f"/>')
    # forks, leaning in from the right
    x = 902
    for i, r in enumerate(forks):
        h = 34 + (i % 3) * 5
        x -= 20
        o.append(_book(x, 254, 17, h, _mix(LANG.get(r["language"], LANG[None]), "#ffffff", .25)))
    return o


def _character(t: dict) -> list[str]:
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
    o.append(f'<path d="M501,286 L499,322 M523,286 L525,320" stroke="#cbbfa6" stroke-width="2.4" stroke-linecap="round"/>'
             f'<rect x="497" y="320" width="4" height="7" rx="1.5" fill="#b7aa90"/><rect x="523" y="318" width="4" height="7" rx="1.5" fill="#b7aa90"/>')
    # hair falling over the front of the shoulders
    o.append(f'<g transform="translate(0,8)"><path d="M476,212 C470,246 468,276 456,304 C474,302 486,286 490,262 C492,244 488,226 476,212 Z" fill="{HAIR}"/>')
    o.append(f'<path d="M548,212 C556,246 558,276 572,304 C552,302 540,286 536,262 C534,244 538,226 548,212 Z" fill="{HAIR}"/></g>')
    # head
    o.append('<g transform="translate(0,8)"><g class="head">')
    o.append(f'<ellipse cx="512" cy="200" rx="34" ry="40" fill="{SKIN}"/>')
    o.append(f'<ellipse cx="493" cy="219" rx="6" ry="3.4" fill="{BLUSH}" opacity=".45"/>'
             f'<ellipse cx="531" cy="219" rx="6" ry="3.4" fill="{BLUSH}" opacity=".45"/>')
    o.append('<g class="eyes"><ellipse cx="499" cy="206" rx="3.3" ry="4.2" fill="#2a1c13"/>'
             '<ellipse cx="525" cy="206" rx="3.3" ry="4.2" fill="#2a1c13"/>'
             '<circle cx="500.2" cy="204.6" r="1.1" fill="#fff"/><circle cx="526.2" cy="204.6" r="1.1" fill="#fff"/></g>')
    o.append(f'<path d="M491,192 Q499,187 507,191 M517,191 Q525,187 533,192" fill="none" stroke="{HAIR}" stroke-width="2.4" stroke-linecap="round"/>')
    o.append(f'<path d="M512,210 Q508.5,217 513,218.5" fill="none" stroke="#d9a58a" stroke-width="1.7" stroke-linecap="round"/>')
    o.append('<path d="M503,226 Q512,233 521,226" fill="none" stroke="#b5574a" stroke-width="2.2" stroke-linecap="round"/>')
    # round glasses
    o.append('<g fill="#ffffff" fill-opacity=".14" stroke="#3a2a1f" stroke-width="2">'
             '<circle cx="499" cy="206" r="10.5"/><circle cx="525" cy="206" r="10.5"/></g>'
             '<path d="M509.5,205 Q512,202 514.5,205 M488.5,204 L479,201 M535.5,204 L545,201" fill="none" stroke="#3a2a1f" stroke-width="2"/>')
    # fringe with a side parting
    o.append(f'<path d="M476,214 C468,168 490,148 514,148 C542,148 560,168 550,214 C548,196 542,184 532,176 '
             f'C520,186 500,186 488,194 C482,200 478,206 476,214 Z" fill="{HAIR}"/>')
    o.append(f'<path d="M500,156 C514,152 530,155 540,164" fill="none" stroke="{HAIR_HI}" stroke-width="3" stroke-linecap="round" opacity=".8"/>')
    o.append('</g></g>')
    # crossed legs resting on the bench
    o.append(f'<path d="M424,447 C424,420 468,410 512,416 C558,410 604,420 606,447 Z" fill="{JEANS}"/>')
    o.append(f'<path d="M512,418 C530,428 552,434 586,436" fill="none" stroke="{JEANS_SHADE}" stroke-width="3" stroke-linecap="round"/>')
    # arms reaching to the keyboard
    o.append(f'<path d="M440,300 C424,330 420,370 428,396 C436,410 460,418 486,416" fill="none" stroke="{HOODIE_SHADE}" stroke-width="35" stroke-linecap="round"/>'
             f'<path d="M440,300 C424,330 420,370 428,396 C436,410 460,418 486,416" fill="none" stroke="{HOODIE_ARM}" stroke-width="31" stroke-linecap="round"/>')
    o.append(f'<path d="M586,300 C604,330 608,368 600,394 C594,406 574,414 552,413" fill="none" stroke="{HOODIE_SHADE}" stroke-width="35" stroke-linecap="round"/>'
             f'<path d="M586,300 C604,330 608,368 600,394 C594,406 574,414 552,413" fill="none" stroke="{HOODIE_ARM}" stroke-width="31" stroke-linecap="round"/>')
    # laptop: keyboard, hands, lid (screen faces her, we see the lid's back)
    o.append('<path d="M462,428 L590,420 L602,431 L474,440 Z" fill="#8c9198"/>')
    o.append(f'<ellipse class="hand" cx="497" cy="423" rx="11" ry="6.5" fill="{SKIN}"/>')
    o.append(f'<ellipse class="hand hand2" cx="538" cy="420" rx="11" ry="6.5" fill="{SKIN}"/>')
    o.append('<path d="M530,344 L614,336 L607,423 L523,428 Z" fill="#6c7178"/>'
             '<path d="M530,344 L614,336 L613,343 L529,351 Z" fill="#7d838a"/>')
    o.append('<g transform="translate(570,382) rotate(-5)"><rect x="-15" y="-9" width="30" height="18" rx="5" fill="#f3c74b"/>'
             f'<text x="0" y="4.5" font-family="{SANS}" font-size="11" font-weight="700" text-anchor="middle" fill="#2a1c13">{{ }}</text></g>')
    o.append('<circle cx="590" cy="408" r="6" fill="#ef8a6b"/>')
    return o


def _desk_and_floor(t: dict, data: dict) -> list[str]:
    o = []
    # rug
    for i in range(9):
        o.append(f'<ellipse cx="500" cy="520" rx="{278 - i * 30}" ry="{36 - i * 3.9:.1f}" fill="{t["rug1"] if i % 2 == 0 else t["rug2"]}"/>')
    # bench / desk
    o.append(f'<rect x="306" y="462" width="12" height="56" fill="{t["desk_edge"]}"/><rect x="681" y="462" width="12" height="56" fill="{t["desk_edge"]}"/>')
    o.append(f'<rect x="270" y="445" width="460" height="24" rx="6" fill="{t["desk"]}"/>'
             f'<rect x="270" y="463" width="460" height="6" rx="3" fill="{t["desk_edge"]}"/>')
    # envelope with a followers badge
    o.append('<g><rect x="284" y="405" width="62" height="40" rx="3" fill="#ffffff" stroke="#2a1c13" stroke-width="2.5"/>'
             '<path d="M286,407 L315,428 L344,407 M286,443 L309,424 M344,443 L321,424" fill="none" stroke="#2a1c13" stroke-width="1.8"/></g>')
    f = data["followers"]
    label = "99+" if f > 99 else str(f)
    o.append(f'<circle cx="346" cy="404" r="{10 if len(label) < 3 else 12}" fill="#d9583b"/>'
             f'<text x="346" y="408" font-family="{SANS}" font-size="10.5" font-weight="700" text-anchor="middle" fill="#fff">{label}</text>')
    # mug with steam
    o.append('<path d="M624,421 c-9,0 -9,14 0,14" fill="none" stroke="#4f8a5b" stroke-width="3"/>'
             '<rect x="624" y="417" width="22" height="28" rx="4" fill="#5f9e69"/>')
    for cls, x in (("steam", 630), ("steam steam2", 639)):
        o.append(f'<path class="{cls}" d="M{x},410 q-4,-6 0,-11 q4,-5 0,-11" fill="none" stroke="{t["sub"]}" stroke-width="2" stroke-linecap="round"/>')
    # lamp
    if t["glow"]:
        o.append(f'<circle class="glow" cx="686" cy="412" r="80" fill="url(#lampglow)"/>')
    o.append('<path d="M672,409 L700,409 L686,388 Z" fill="#c8613f"/><rect x="685" y="409" width="3" height="31" fill="#2a1c13"/>'
             '<ellipse cx="686.5" cy="442" rx="11" ry="3.5" fill="#2a1c13"/>')
    if t["glow"]:
        o.append('<ellipse cx="686" cy="410" rx="11" ry="3" fill="#ffe7a3"/>')
    # cat
    o.append('<path class="tail" d="M868,522 C890,520 896,500 886,488" fill="none" stroke="#c98d55" stroke-width="7" stroke-linecap="round"/>')
    o.append('<ellipse cx="850" cy="514" rx="26" ry="21" fill="#d9a26b"/>'
             '<ellipse cx="850" cy="522" rx="15" ry="9" fill="#e7bb8a"/>'
             '<path d="M836,482 L834,462 L848,474 Z M864,482 L866,462 L852,474 Z" fill="#d9a26b"/>'
             '<path d="M838,476 L837,467 L844,473 Z M862,476 L863,467 L856,473 Z" fill="#f0b9a1"/>'
             '<circle cx="850" cy="486" r="16" fill="#d9a26b"/>'
             '<g class="eyes"><circle cx="844" cy="485" r="2.1" fill="#2a1c13"/><circle cx="856" cy="485" r="2.1" fill="#2a1c13"/></g>'
             '<path d="M847,492 Q850,495 853,492" fill="none" stroke="#2a1c13" stroke-width="1.5" stroke-linecap="round"/>'
             '<rect x="838" y="526" width="24" height="3" rx="1.5" fill="#c98d55"/>')
    return o


def room(data: dict, theme: str, now: dt.datetime) -> str:
    t = THEMES[theme]
    night = theme == "dark"
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
         f'aria-label="{escape(identity(data)[0])} coding on a laptop in a cosy room">',
         f"<style>{CSS}</style>",
         '<defs>'
         f'<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["sky_top"]}"/><stop offset="1" stop-color="{t["sky_bottom"]}"/></linearGradient>'
         f'<linearGradient id="shade" x1="0" y1="0" x2="1" y2="0"><stop offset=".55" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity="{t["shade_op"]}"/></linearGradient>'
         f'<radialGradient id="lampglow"><stop offset="0" stop-color="#ffd98a" stop-opacity="{t["glow"]}"/><stop offset="1" stop-color="#ffd98a" stop-opacity="0"/></radialGradient>'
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

    name, subtitle, _ = identity(data)
    o.append(f'<text x="26" y="44" font-family="{SERIF}" font-size="30" font-weight="700" fill="{t["ink"]}">{escape(name)}</text>')
    o.append(f'<text x="27" y="68" font-family="{SANS}" font-size="15" fill="{t["sub"]}">{escape(subtitle)}</text>')
    handle = f"@{USERNAME}"
    pw = 24 + len(handle) * 8.2
    o.append(f'<rect x="{W - 24 - pw:.0f}" y="22" width="{pw:.0f}" height="34" rx="17" fill="{t["pill"]}" stroke="{t["wall_line"]}"/>'
             f'<text x="{W - 24 - pw / 2:.0f}" y="44" font-family="{SANS}" font-size="14" font-weight="600" text-anchor="middle" fill="{t["ink"]}">{escape(handle)}</text>')

    o += _window(t, night)
    o += _frames(t, featured_repos(data))
    o += _clock(t, now)
    o += _shelves(t, data)
    o += _desk_and_floor(t, data)
    o += _character(t)
    o.append(f'<rect width="{W}" height="{H}" fill="url(#shade)"/>')

    cap = "books = repos · plant = last 30 days · envelope = followers"
    cw = len(cap) * 6.6 + 36
    o.append(f'<rect x="{500 - cw / 2:.0f}" y="532" width="{cw:.0f}" height="28" rx="14" fill="{t["pill"]}" opacity=".92"/>'
             f'<text x="500" y="551" font-family="{SANS}" font-size="12.5" text-anchor="middle" fill="{t["sub"]}">{escape(cap)}</text>')
    o.append("</g></svg>")
    return "\n".join(o)


# ------------------------------------------------------- framed repo cards --
def frame_card(idx: int, repo: dict, theme: str) -> str:
    t = THEMES[theme]
    CW, CH = 400, 290
    fill = (t["f1"], t["f2"], t["f3"])[(idx - 1) % 3]
    desc = _description(repo)
    col = LANG.get(repo.get("language"), LANG[None])
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {CW} {CH}" width="{CW}" height="{CH}">',
         f'<rect width="{CW}" height="{CH}" rx="18" fill="{t["card_bg"]}"/>',
         f'<rect x="22" y="22" width="{CW - 44}" height="{CH - 44}" fill="{fill}" stroke="{t["frame"]}" stroke-width="9"/>',
         f'<text x="46" y="70" font-family="{SANS}" font-size="12" letter-spacing="2.5" fill="#6b5847">FRAME {idx:02d}</text>',
         f'<text x="46" y="104" font-family="{SERIF}" font-size="25" font-weight="700" fill="#2a1c13">{escape(_title(repo["name"]))}</text>']
    for i, line in enumerate(_wrap(desc, 36, 4)):
        o.append(f'<text x="46" y="{138 + i * 23}" font-family="{SANS}" font-size="16" fill="#3d2c20">{escape(line)}</text>')
    lang = repo.get("language") or "—"
    o.append(f'<circle cx="52" cy="{CH - 51}" r="6" fill="{col}"/>'
             f'<text x="64" y="{CH - 46}" font-family="{SANS}" font-size="14" fill="#3d2c20">{escape(lang)}</text>'
             f'<text x="{CW - 46}" y="{CH - 46}" font-family="{SANS}" font-size="14" text-anchor="end" fill="#3d2c20">'
             f'★ {repo.get("stars", 0)}   ⑂ {repo.get("forks", 0)}</text>')
    o.append("</svg>")
    return "\n".join(o)


# -------------------------------------------------------------------- main --
START, END = "<!-- room:start -->", "<!-- room:end -->"


def readme_block(data: dict) -> str:
    name, subtitle, tagline = identity(data)
    featured = featured_repos(data)
    lines = [START, "<!-- Written by scripts/generate_room.py: edits inside this block are overwritten. -->",
             "<picture>",
             '  <source media="(prefers-color-scheme: dark)" srcset="assets/room-dark.svg" />',
             f'  <img src="assets/room-light.svg" width="100%" alt="{escape(name)}, {escape(subtitle)}, coding on a laptop '
             'in a cosy room. The picture frames on the wall are her projects and the books on the shelf are her repositories." />',
             "</picture>", "", '<p align="center">', f"  {escape(tagline)}", "</p>", ""]
    for i, repo in enumerate(featured, 1):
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


def main() -> None:
    data = sample_data() if "--offline" in sys.argv else fetch_live()
    now = dt.datetime.now(dt.timezone.utc)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        (OUT_DIR / f"room-{theme}.svg").write_text(room(data, theme, now), encoding="utf-8")
        for i, repo in enumerate(featured_repos(data), 1):
            (OUT_DIR / f"frame-{i}-{theme}.svg").write_text(frame_card(i, repo, theme), encoding="utf-8")
    print(f"Wrote SVGs to {OUT_DIR}")
    if "--offline" not in sys.argv:
        update_readme(data)
        print(f"Updated {README.name}")


if __name__ == "__main__":
    main()
