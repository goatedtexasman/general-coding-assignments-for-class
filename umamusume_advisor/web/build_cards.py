#!/usr/bin/env python3
"""
Builds web/data/cards.json, the support card list the web page uses for the
deck builder, from GameTora's public data files (https://gametora.com).

    python3 build_cards.py

Run it again when new cards come out. Only the Python standard library is used.
"""

import datetime
import json
import os
import urllib.request

BASE = "https://gametora.com"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "cards.json")
TYPES = {"intelligence": "wit"}  # GameTora calls Wit "intelligence"

# GameTora keeps old versions of some events. Each server is at a point in this
# list; Global ("en") is at "pre_2_5th_anni" (from GameTora's site code). An old
# version applies if it was still current at that point.
PERIODS = ["pre_aoharu", "pre_2021_12_27", "pre_first_anni", "pre_mant", "pre_gl", "pre_nar",
           "pre_2nd_anni", "pre_2_5th_anni", "pre_3rd_anni", "pre_gff", "pre_2024_wedding",
           "pre_mecha", "pre_tl", "pre_dyi", "pre_sp_removal", "pre_yhs", "pre_santa_anita",
           "pre_breeders", "pre_tracen_ken", "present"]
SERVER = "pre_2_5th_anni"
# Reward codes kept for the page; the rest are conditions and notes.
KEEP = {"sp", "st", "po", "gu", "in", "5s", "en", "me", "mo", "bo", "pt", "sk", "sr", "sg", "se", "he"}


def pick_version(ev):
    """The event as it is on Global: the oldest saved version still current then."""
    best, best_i = ev, len(PERIODS)
    for extra in ev[3:]:
        if isinstance(extra, list) and extra and extra[0] == 9:
            for period, data in extra[1]:
                i = PERIODS.index(period) if period in PERIODS else -1
                if i >= PERIODS.index(SERVER) and i < best_i:
                    best, best_i = data, i
    return best


def events_of(entry, rewards, skill_name):
    """[{c: [{o: 'Top', r: [[code, value, skill], ...]}]}] for one card."""
    out = []
    groups = [g for g in entry[1:] if isinstance(g, list)]
    for group in groups:
        for ev in group:
            if not (isinstance(ev, list) and len(ev) >= 2 and isinstance(ev[1], list)):
                continue
            ev = pick_version(ev)
            choices = ev[1]
            labels = {1: ["Only option"], 2: ["Top", "Bottom"], 3: ["Top", "Middle", "Bottom"]}.get(
                len(choices), [f"Option {i + 1}" for i in range(len(choices))])
            cs = []
            for label, ch in zip(labels, choices):
                rs = []
                for idx in ch[1] if isinstance(ch[1], list) else []:
                    r = rewards[idx] if isinstance(idx, int) and idx < len(rewards) else None
                    if not r or r[0] not in KEEP:
                        continue
                    code, val = r[0], r[1] if len(r) > 1 else None
                    ref = r[2] if len(r) > 2 else None
                    if code in ("sk", "sg"):
                        ref = skill_name.get(ref)
                    elif code == "sr":
                        ref = " or ".join(f"{skill_name.get(x['d'], '?')} {x['v']}" for x in ref or [])
                    elif code != "bo":
                        ref = None
                    if code == "bo" and rs and any(x[0] == "bo" for x in rs):
                        continue  # one bond entry per choice is enough
                    rs.append([code, val if isinstance(val, str) else None, ref if code != "bo" else None])
                cs.append({"o": label, "r": rs})
            if any(c["r"] for c in cs):
                out.append({"c": cs})
    return out



def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "uma-advisor-card-builder"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    manifest = get("/data/manifests/umamusume.json")
    data = lambda key: get(f"/data/umamusume/{key}.{manifest[key]}.json")
    cards, effects, skills = data("support-cards"), data("support_effects"), data("skills")
    rewards = data("dict/evrew")
    event_entries = {}
    for key in ("training_events/ssr", "training_events/sr", "training_events/friend", "training_events/group"):
        for entry in data(key):
            event_entries.setdefault(entry[0], entry)

    skill_name = {s["id"]: s.get("enname") or s.get("name_en") or s.get("jpname") for s in skills}
    names = lambda ids: [skill_name[i] for i in ids if i in skill_name]

    out = []
    for c in cards:
        e = {str(row[0]): row[1:] for row in c["effects"]}
        u = c.get("unique") or {}
        out.append({
            "id": c["support_id"],
            "n": c["char_name"],
            "t": (c.get("title_en") or c.get("title_ja") or "").strip("[]"),
            "ty": TYPES.get(c["type"], c["type"]),
            "r": c["rarity"],
            "gl": bool(c.get("release_en")),
            "e": e,
            "u": {"lv": u["level"], "e": [[x["type"], x["value"]] for x in u.get("effects", [])]} if u else None,
            "h": names(c.get("hints", {}).get("hint_skills", [])),
            "ev": names(c.get("event_skills", [])),
            "evs": events_of(event_entries.get(c["support_id"]) or event_entries.get(c["char_id"]) or [None],
                             rewards, skill_name),
        })
    out.sort(key=lambda x: (-x["r"], x["n"], x["id"]))
    eff = {str(x["id"]): [x.get("name_en") or x.get("name_en_eon") or x.get("name_ja"), x.get("symbol")]
           for x in effects}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"source": "GameTora.com", "saved": datetime.date.today().isoformat(),
                   "effects": eff, "cards": out}, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {len(out)} cards ({sum(c['gl'] for c in out)} on Global) to {OUT}")


if __name__ == "__main__":
    main()
