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


def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "uma-advisor-card-builder"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    manifest = get("/data/manifests/umamusume.json")
    data = lambda key: get(f"/data/umamusume/{key}.{manifest[key]}.json")
    cards, effects, skills = data("support-cards"), data("support_effects"), data("skills")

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
