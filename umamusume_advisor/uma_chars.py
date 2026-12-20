"""
Trainees (the Umamusume you're training) for the window app.

Data comes from GameTora.com's character list: each trainee's track, distance
and running style aptitudes and its stat growth bonuses. It isn't kept in the
repository: download() saves it to web/data/characters.json the first time.

The advice uses the trainee's best distance(s) for its stat targets: with more
than one best distance (say Mile A and Medium A) it aims between them.
"""

from __future__ import annotations

import datetime
import json
import os
import urllib.request

import uma_advisor as adv

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "web", "data", "characters.json")
BASE = "https://gametora.com"
GRADES = "SABCDEFG"
# GameTora's aptitude list order.
APT = ["turf", "dirt", "sprint", "mile", "medium", "long", "front", "pace", "late", "end"]
DIST = ["sprint", "mile", "medium", "long"]
STYLE_NAME = {"front": "Front", "pace": "Pace", "late": "Late", "end": "End"}

_chars: list | None = None


def have_file() -> bool:
    return os.path.exists(FILE)


def _get(path: str):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "uma-advisor"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def download() -> int:
    """Fetch the trainee list from GameTora and save it. Returns how many."""
    global _chars
    manifest = _get("/data/manifests/umamusume.json")
    raw = _get(f"/data/umamusume/character-cards.{manifest['character-cards']}.json")
    out = []
    for c in raw:
        apt = c.get("aptitude") or []
        if len(apt) != len(APT):
            continue
        out.append({"id": c["card_id"], "n": c.get("name_en") or c.get("name_jp", "?"),
                    "t": (c.get("title_en_gl") or c.get("title") or "").strip("[]"),
                    "gl": bool(c.get("release_en")), "apt": dict(zip(APT, apt)),
                    "sb": dict(zip(adv.STATS, c.get("stat_bonus") or [0] * 5))})
    out.sort(key=lambda x: (x["n"], x["t"]))
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump({"source": "GameTora.com", "saved": datetime.date.today().isoformat(),
                   "chars": out}, f, ensure_ascii=False, separators=(",", ":"))
    _chars = None
    return len(out)


def chars() -> list:
    global _chars
    if _chars is None:
        try:
            with open(FILE, encoding="utf-8") as f:
                _chars = json.load(f)["chars"]
        except (OSError, ValueError, KeyError):
            return []
    return _chars


def get(cid) -> dict | None:
    return next((c for c in chars() if str(c["id"]) == str(cid)), None)


def label(c: dict) -> str:
    return f"{c['n']} [{c['t']}]" if c.get("t") else c["n"]


def search(q: str, global_only: bool = True) -> list:
    q = q.strip().lower()
    return [c for c in chars() if (c["gl"] or not global_only)
            and (not q or q in label(c).lower())]


def best_distances(c: dict) -> list[str]:
    """The distances with its best aptitude grade."""
    rank = {d: GRADES.index(c["apt"][d]) if c["apt"][d] in GRADES else 9 for d in DIST}
    top = min(rank.values())
    return [d for d in DIST if rank[d] == top]


def distance_key(c: dict) -> str:
    """The advisor's distance for this trainee: one distance, or a blend such as
    'mile+medium' whose stat targets are the average of both."""
    best = best_distances(c)
    key = "+".join(best)
    if key not in adv.TARGETS:
        adv.TARGETS[key] = {s: round(sum(adv.TARGETS[d][s] for d in best) / len(best))
                            for s in adv.STATS}
    return key


def describe(c: dict) -> str:
    a = c["apt"]
    dist = "  ".join(f"{d.capitalize()} {a[d]}" for d in DIST)
    style = "  ".join(f"{STYLE_NAME[s]} {a[s]}" for s in STYLE_NAME)
    growth = ", ".join(f"{s.capitalize()} +{v}%" for s, v in c["sb"].items() if v)
    return (f"Turf {a['turf']}  Dirt {a['dirt']}  |  {dist}\n{style}"
            + (f"  |  growth {growth}" if growth else ""))
