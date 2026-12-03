#!/usr/bin/env python3
"""Generate an animated "aquarium" for a GitHub profile README.

Fish = your public repos (sized by stars), seaweed = daily contributions over
the last 30 days, bubbles = how active those 30 days were. Also writes a
"tank keeper" profile card and one "specimen" card per featured repo, each in
a dark and a light version.

Standard library only, so the GitHub Action needs no installs.

Usage:
    python scripts/generate_aquarium.py            # live data from GitHub
    python scripts/generate_aquarium.py --offline  # sample data, for previews
Set GITHUB_TOKEN to raise rate limits and enable the contribution calendar.
"""
from __future__ import annotations

import base64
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
DISPLAY_NAME = "Ioana Preda"
TAGLINE = "Data scientist turning clinical lab data into pipelines people can trust. Sports analytics and ESP32 tinkering on the side."
META = ["London", "Health Data Insight"]  # shown on the keeper card
FEATURED = ["credible-passer", "runners-injury", "plant-watering-system"]
# Optional nicer titles / descriptions for the specimen cards
OVERRIDES = {
    "runners-injury": {
        "title": "RunSignal",
        "description": "Injury-risk analytics for runners: wearable, wellness and food-photo data in, a daily readiness score out.",
    },
    "credible-passer": {
        "description": "Rates passers in women's football by completion above expectation, with honest uncertainty on every rating.",
    },
    "plant-watering-system": {
        "description": "ESP32 firmware and an Android app for remote soil-moisture monitoring and pump control over MQTT.",
    },
}
INCLUDE_FORKS = True     # forks appear as small fish
OUT_DIR = Path(__file__).resolve().parent.parent / "assets"

LANG = {  # colour, badge text
    "Python": ("#3572A5", "Py"), "Jupyter Notebook": ("#DA5B0B", "Nb"),
    "C++": ("#f34b7d", "C++"), "C": ("#555555", "C"), "Kotlin": ("#A97BFF", "Kt"),
    "JavaScript": ("#f1e05a", "JS"), "TypeScript": ("#3178c6", "TS"),
    "HTML": ("#e34c26", "<>"), "CSS": ("#663399", "CSS"), "R": ("#198CE7", "R"),
    "Swift": ("#F05138", "Sw"), "Shell": ("#89e051", "sh"), "Ruby": ("#701516", "Rb"),
    "Java": ("#b07219", "Jv"), "Go": ("#00ADD8", "Go"), "Rust": ("#dea584", "Rs"),
    None: ("#8b949e", "··"),
}

THEMES = {
    "dark": dict(
        water_top="#0b1f3a", water_bottom="#14365c", ray="#ffffff", ray_op=0.05,
        sand="#6b5a44", sand2="#7d6a50", weed="#4fae7b", text="#cfe3f5",
        sub="#8fb3d1", accent="#7dd3fc", bubble="#a5d8ff",
        card="#16324f", card2="#1e4268", card_stroke="#2c5680", label="#e6f1fb",
    ),
    "light": dict(
        water_top="#bfe6ff", water_bottom="#7cc4f0", ray="#ffffff", ray_op=0.25,
        sand="#e3c98f", sand2="#d6b977", weed="#2f8f5b", text="#0b2540",
        sub="#2c4f73", accent="#0369a1", bubble="#ffffff",
        card="#e8f4fd", card2="#d3eafb", card_stroke="#a7cde9", label="#0b2540",
    ),
}
FONT = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"


# -------------------------------------------------------------- data fetch --
def _get(url: str, token: str | None, data: bytes | None = None):
    req = urllib.request.Request(url, data=data)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "profile-aquarium")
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
    if not INCLUDE_FORKS:
        repos = [r for r in repos if not r["fork"]]

    try:
        avatar = _get(user["avatar_url"] + "&s=200", None)
        avatar_uri = "data:image/png;base64," + base64.b64encode(avatar).decode()
    except Exception:
        avatar_uri = None

    days = None
    if token:  # contribution calendar via GraphQL
        q = {"query": "query($l:String!){user(login:$l){contributionsCollection{contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}",
             "variables": {"l": USERNAME}}
        try:
            res = json.loads(_get("https://api.github.com/graphql", token, json.dumps(q).encode()))
            weeks = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
            days = [d["contributionCount"] for w in weeks for d in w["contributionDays"]][-30:]
        except Exception as e:  # fall back to public events below
            print("GraphQL calendar unavailable:", e, file=sys.stderr)
    if days is None:
        days = [0] * 30
        try:
            events = json.loads(_get(f"{api}/users/{USERNAME}/events/public?per_page=100", token))
            today = dt.date.today()
            for ev in events:
                d = dt.date.fromisoformat(ev["created_at"][:10])
                i = 29 - (today - d).days
                if 0 <= i < 30:
                    days[i] += max(1, len(ev.get("payload", {}).get("commits", []) or []))
        except Exception as e:
            print("Events unavailable:", e, file=sys.stderr)

    return dict(
        name=user.get("name") or DISPLAY_NAME,
        followers=user.get("followers", 0),
        public_repos=user.get("public_repos", len(repos)),
        avatar=avatar_uri,
        repos=[dict(name=r["name"], stars=r["stargazers_count"], forks=r["forks_count"],
                    language=r["language"], description=r["description"] or "", fork=r["fork"])
               for r in repos],
        days=days,
    )


def sample_data() -> dict:
    rnd = random.Random(7)
    return dict(
        name=DISPLAY_NAME, followers=12, public_repos=5, avatar=None,
        repos=[
            dict(name="credible-passer", stars=3, forks=0, language="Python", description="", fork=False),
            dict(name="runners-injury", stars=2, forks=1, language="Python", description="", fork=False),
            dict(name="plant-watering-system", stars=1, forks=0, language="C++", description="", fork=False),
            dict(name="javascript-exercises", stars=0, forks=0, language="JavaScript", description="", fork=True),
            dict(name="css-exercises", stars=0, forks=0, language="CSS", description="", fork=True),
        ],
        days=[rnd.choice([0, 0, 1, 2, 3, 5, 8, 4, 6, 11]) for _ in range(30)],
    )


# ----------------------------------------------------------------- drawing --
def fish_shape(length: float, body: str, badge: str, badge_fg: str, flip: bool = False) -> str:
    """A fish centred on (0,0), facing right (or left if flip). The badge is never mirrored."""
    L, H = length, length * 0.42
    tail = (f'<path class="tail" d="M{-L*0.38:.1f},0 L{-L*0.62:.1f},{-H*0.55:.1f} '
            f'Q{-L*0.52:.1f},0 {-L*0.62:.1f},{H*0.55:.1f} Z" fill="{body}"/>')
    bodyp = (f'<path d="M{L*0.42:.1f},0 Q{L*0.22:.1f},{-H*0.62:.1f} {-L*0.18:.1f},{-H*0.42:.1f} '
             f'Q{-L*0.42:.1f},{-H*0.25:.1f} {-L*0.42:.1f},0 Q{-L*0.42:.1f},{H*0.25:.1f} {-L*0.18:.1f},{H*0.42:.1f} '
             f'Q{L*0.22:.1f},{H*0.62:.1f} {L*0.42:.1f},0 Z" fill="{body}"/>')
    fin = (f'<path d="M{-L*0.02:.1f},{-H*0.4:.1f} Q{L*0.06:.1f},{-H*0.85:.1f} {L*0.16:.1f},{-H*0.46:.1f} Z" '
           f'fill="{body}" opacity="0.85"/>')
    eye = (f'<circle cx="{L*0.26:.1f}" cy="{-H*0.08:.1f}" r="{max(2.2, L*0.04):.1f}" fill="#0d1117"/>'
           f'<circle cx="{L*0.27:.1f}" cy="{-H*0.11:.1f}" r="{max(0.8, L*0.013):.1f}" fill="#fff"/>')
    s = L * 0.24
    fs = s * (0.62 if len(badge) <= 2 else 0.44)
    bx = L * 0.06 if flip else -L * 0.06
    badge_svg = (f'<rect x="{bx - s/2:.1f}" y="{-s/2:.1f}" width="{s:.1f}" height="{s:.1f}" rx="{s*0.12:.1f}" fill="#fff" opacity="0.92"/>'
                 f'<text x="{bx:.1f}" y="{s*0.22:.1f}" font-family="{FONT}" font-weight="700" font-size="{fs:.1f}" '
                 f'text-anchor="middle" fill="{badge_fg}">{escape(badge)}</text>')
    fish = tail + bodyp + fin + eye
    if flip:
        fish = f'<g transform="scale(-1,1)">{fish}</g>'
    return fish + badge_svg


def aquarium(data: dict, theme: str) -> str:
    t = THEMES[theme]
    W, Hh = 1000, 420
    sand_y = 360
    rnd = random.Random(42)
    out = []
    css = f"""
    .swimR {{ animation: swimR var(--d) linear infinite; animation-delay: var(--dl); }}
    .swimL {{ animation: swimL var(--d) linear infinite; animation-delay: var(--dl); }}
    @keyframes swimR {{ from {{ transform: translateX(-160px); }} to {{ transform: translateX({W+160}px); }} }}
    @keyframes swimL {{ from {{ transform: translateX({W+160}px); }} to {{ transform: translateX(-160px); }} }}
    .bob {{ animation: bob var(--b) ease-in-out infinite alternate; }}
    @keyframes bob {{ from {{ transform: translateY(-6px); }} to {{ transform: translateY(6px); }} }}
    .tail {{ transform-box: fill-box; transform-origin: 100% 50%; animation: wag .6s ease-in-out infinite alternate; }}
    @keyframes wag {{ from {{ transform: scaleY(1); }} to {{ transform: scaleY(.7); }} }}
    .weed {{ transform-box: fill-box; transform-origin: 50% 100%; animation: sway var(--s) ease-in-out infinite alternate; }}
    @keyframes sway {{ from {{ transform: rotate(-4deg); }} to {{ transform: rotate(4deg); }} }}
    .bub {{ animation: rise var(--r) linear infinite; animation-delay: var(--rd); }}
    @keyframes rise {{ 0% {{ transform: translateY(0); opacity: 0; }} 10% {{ opacity: .8; }} 100% {{ transform: translateY(-{sand_y}px); opacity: 0; }} }}
    .ray {{ animation: shimmer 7s ease-in-out infinite alternate; }}
    @keyframes shimmer {{ from {{ opacity: .4; }} to {{ opacity: 1; }} }}
    @media (prefers-reduced-motion: reduce) {{ * {{ animation: none !important; }} }}
    """
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {Hh}" width="{W}" height="{Hh}" role="img" '
               f'aria-label="{escape(USERNAME)} repositories as fish in an aquarium">')
    out.append(f"<style>{css}</style>")
    out.append(f'<defs><linearGradient id="w" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["water_top"]}"/>'
               f'<stop offset="1" stop-color="{t["water_bottom"]}"/></linearGradient>'
               f'<clipPath id="c"><rect width="{W}" height="{Hh}" rx="22"/></clipPath></defs>')
    out.append('<g clip-path="url(#c)">')
    out.append(f'<rect width="{W}" height="{Hh}" fill="url(#w)"/>')
    # light rays
    for x in (120, 330, 560, 780):
        out.append(f'<polygon class="ray" points="{x},0 {x+70},0 {x+10},{sand_y} {x-70},{sand_y}" '
                   f'fill="{t["ray"]}" fill-opacity="{t["ray_op"]}"/>')

    # seaweed = last 30 days of contributions
    days = data["days"] or [0] * 30
    peak = max(max(days), 1)
    n = len(days)
    for i, c in enumerate(days):
        x = 30 + i * (W - 60) / max(n - 1, 1) + rnd.uniform(-6, 6)
        h = 18 + (c / peak) * 150 if c else rnd.uniform(8, 16)
        k = rnd.choice([-1, 1]) * rnd.uniform(6, 12)
        d = f"M{x:.1f},{sand_y+4} C{x+k:.1f},{sand_y-h*0.33:.1f} {x-k:.1f},{sand_y-h*0.66:.1f} {x+k*0.4:.1f},{sand_y-h:.1f}"
        out.append(f'<path class="weed" style="--s:{rnd.uniform(2.5, 4.5):.1f}s" d="{d}" stroke="{t["weed"]}" '
                   f'stroke-width="{rnd.uniform(4, 6):.1f}" fill="none" stroke-linecap="round" opacity="{0.75 + 0.25*(c>0):.2f}"/>')

    # fish = repos, sized by stars (forks are small)
    repos = sorted(data["repos"], key=lambda r: (-r["stars"], r["name"]))[:14]
    lanes = [70, 115, 160, 205, 250, 290]
    for i, r in enumerate(repos):
        col, badge = LANG.get(r["language"], LANG[None])
        badge_fg = "#0d1117" if r["language"] in ("JavaScript", "Shell", "Rust") else col
        length = (46 if r["fork"] else 78) + 22 * math.log1p(r["stars"])
        length = min(length, 160)
        right = i % 2 == 0
        y = lanes[i % len(lanes)] + rnd.uniform(-10, 10)
        dur = rnd.uniform(26, 40) * (0.8 if r["fork"] else 1)
        delay = -rnd.uniform(0, dur)
        shape = fish_shape(length, col, badge, badge_fg, flip=not right)
        label = (f'<text y="{length*0.42 + 14:.1f}" font-family="{FONT}" font-size="12" text-anchor="middle" '
                 f'fill="{t["label"]}" opacity="0.9">{escape(r["name"])}</text>')
        out.append(f'<g class="{"swimR" if right else "swimL"}" style="--d:{dur:.1f}s;--dl:{delay:.1f}s">'
                   f'<g transform="translate(0,{y:.1f})"><g class="bob" style="--b:{rnd.uniform(1.6, 2.8):.1f}s">'
                   f'{shape}{label}</g></g></g>')

    # bubbles = activity
    active = sum(days)
    nb = max(6, min(36, 6 + active // 2))
    for _ in range(nb):
        x = rnd.uniform(20, W - 20)
        rr = rnd.uniform(2, 5.5)
        out.append(f'<circle class="bub" style="--r:{rnd.uniform(6, 12):.1f}s;--rd:-{rnd.uniform(0, 12):.1f}s" '
                   f'cx="{x:.1f}" cy="{sand_y - 2}" r="{rr:.1f}" fill="none" stroke="{t["bubble"]}" stroke-width="1.3"/>')

    # sand
    out.append(f'<path d="M0,{sand_y} Q{W*0.2},{sand_y-14} {W*0.45},{sand_y-4} T{W},{sand_y-8} V{Hh} H0 Z" fill="{t["sand"]}"/>')
    for _ in range(40):
        out.append(f'<circle cx="{rnd.uniform(0, W):.0f}" cy="{rnd.uniform(sand_y+8, Hh-6):.0f}" r="{rnd.uniform(1, 2.4):.1f}" fill="{t["sand2"]}"/>')
    out.append(f'<text x="28" y="40" font-family="{FONT}" font-size="15" letter-spacing="2" fill="{t["text"]}">AQUARIUM · @{escape(USERNAME.upper())}</text>')
    out.append(f'<text x="{W-24}" y="{Hh-18}" font-family="{FONT}" font-size="12" text-anchor="end" fill="{t["text"]}" opacity=".85">'
               f'fish = repos, by stars · seaweed = contributions · bubbles = the last 30 days</text>')
    out.append("</g></svg>")
    return "\n".join(out)


def _wrap(text: str, width: int, max_lines: int) -> list[str]:
    lines = textwrap.wrap(text, width) or [""]
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,;: ") + "…"
    return lines


def _card_frame(W: int, H: int, t: dict, extra_css: str = "") -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f"<style>@keyframes up {{ 0% {{ transform: translateY(0); opacity: 0 }} 20% {{ opacity: .7 }} 100% {{ transform: translateY(-60px); opacity: 0 }} }}"
        f" .b {{ animation: up 5s linear infinite; }} .b2 {{ animation-delay: -2.5s; }}"
        f" @keyframes drift {{ from {{ transform: translateX(-4px) }} to {{ transform: translateX(4px) }} }}"
        f" .drift {{ animation: drift 2.4s ease-in-out infinite alternate; }}"
        f" @media (prefers-reduced-motion: reduce) {{ * {{ animation: none !important; }} }}{extra_css}</style>",
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["card2"]}"/>'
        f'<stop offset="1" stop-color="{t["card"]}"/></linearGradient></defs>',
        f'<rect x="6" y="7" width="{W-12}" height="{H-14}" rx="22" fill="url(#g)" stroke="{t["card_stroke"]}" stroke-width="1.5"/>',
        f'<rect x="28" y="19" width="{W*0.38:.0f}" height="4" rx="2" fill="{t["sub"]}" opacity=".45"/>',
    ]


def keeper_card(data: dict, theme: str) -> str:
    t = THEMES[theme]
    W, H = 1000, 230
    o = _card_frame(W, H, t)
    o.append(f'<text x="44" y="62" font-family="{FONT}" font-size="14" letter-spacing="3" fill="{t["accent"]}">TANK KEEPER</text>')
    o.append(f'<text x="44" y="112" font-family="{SANS}" font-size="38" font-weight="800" fill="{t["text"]}">{escape(data["name"])}</text>')
    for i, line in enumerate(_wrap(TAGLINE, 62, 2)):
        o.append(f'<text x="44" y="{148 + i*24}" font-family="{SANS}" font-size="18" fill="{t["text"]}" opacity=".9">{escape(line)}</text>')
    meta = " · ".join(META + [f'{data["followers"]} followers', f'{data["public_repos"]} repositories'])
    o.append(f'<text x="44" y="206" font-family="{FONT}" font-size="13" fill="{t["sub"]}">{escape(meta)}</text>')
    cx, cy, r = W - 120, H / 2, 72
    o.append(f'<circle cx="{cx}" cy="{cy}" r="{r+5}" fill="{t["accent"]}" opacity=".9"/>')
    if data.get("avatar"):
        o.append(f'<clipPath id="av"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath>'
                 f'<image href="{data["avatar"]}" x="{cx-r}" y="{cy-r}" width="{2*r}" height="{2*r}" clip-path="url(#av)" preserveAspectRatio="xMidYMid slice"/>')
    else:
        initials = "".join(p[0] for p in data["name"].split()[:2]).upper()
        o.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{t["card"]}"/>'
                 f'<text x="{cx}" y="{cy+16}" font-family="{SANS}" font-size="44" font-weight="800" text-anchor="middle" fill="{t["accent"]}">{escape(initials)}</text>')
    o.append(f'<circle class="b" cx="{cx-r-24}" cy="{cy+60}" r="6" fill="none" stroke="{t["sub"]}"/>'
             f'<circle class="b b2" cx="{cx+r+14}" cy="{cy+70}" r="4" fill="none" stroke="{t["sub"]}"/>')
    o.append("</svg>")
    return "\n".join(o)


def specimen_card(idx: int, repo: dict, theme: str) -> str:
    t = THEMES[theme]
    W, H = 490, 230
    ov = OVERRIDES.get(repo["name"], {})
    title = ov.get("title", repo["name"])
    desc = ov.get("description") or repo["description"] or "No description yet."
    col, badge = LANG.get(repo["language"], LANG[None])
    o = _card_frame(W, H, t)
    o.append(f'<text x="34" y="62" font-family="{FONT}" font-size="14" letter-spacing="3" fill="{t["accent"]}">SPECIMEN {idx:02d}</text>')
    o.append(f'<g class="drift"><g transform="translate({W-78},52)">{fish_shape(78, col, badge, col)}</g></g>')
    o.append(f'<text x="34" y="104" font-family="{FONT}" font-size="21" font-weight="700" fill="{t["text"]}">{escape(title)}</text>')
    for i, line in enumerate(_wrap(desc, 46, 3)):
        o.append(f'<text x="34" y="{136 + i*22}" font-family="{SANS}" font-size="16" fill="{t["text"]}" opacity=".88">{escape(line)}</text>')
    lang = repo["language"] or "—"
    o.append(f'<text x="34" y="206" font-family="{FONT}" font-size="14" fill="{t["text"]}">★ {repo["stars"]}   ⑂ {repo["forks"]}</text>'
             f'<circle cx="{180}" cy="201" r="6" fill="{col}"/>'
             f'<text x="194" y="206" font-family="{FONT}" font-size="14" fill="{t["text"]}">{escape(lang)}</text>')
    o.append("</svg>")
    return "\n".join(o)


# -------------------------------------------------------------------- main --
def main() -> None:
    data = sample_data() if "--offline" in sys.argv else fetch_live()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    by_name = {r["name"]: r for r in data["repos"]}
    for theme in THEMES:
        (OUT_DIR / f"aquarium-{theme}.svg").write_text(aquarium(data, theme), encoding="utf-8")
        (OUT_DIR / f"keeper-{theme}.svg").write_text(keeper_card(data, theme), encoding="utf-8")
        for i, name in enumerate(FEATURED, 1):
            repo = by_name.get(name) or dict(name=name, stars=0, forks=0, language=None, description="", fork=False)
            (OUT_DIR / f"specimen-{i}-{theme}.svg").write_text(specimen_card(i, repo, theme), encoding="utf-8")
    print(f"Wrote SVGs to {OUT_DIR}")


if __name__ == "__main__":
    main()
