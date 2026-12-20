"""
Support card deck for the window app.

Card data comes from web/data/cards.json, the same list the phone page uses.
It isn't kept in the repository: the first time, download() builds it from
GameTora.com with web/build_cards.py. The deck is up to 6
cards with their limit breaks. Card pictures read from the training screen are
matched to the deck by a small colour signature of the portrait's face; you
link each new picture to a card once and it is remembered.

What the deck adds to the advice:
  * names the cards on each training,
  * an orange (maxed) card on a training of its own type = rainbow training,
  * cards with a bigger Friendship Bonus count a bit more while bonding,
  * each card's events with the best choice right now.
"""

from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CARDS_FILE = os.path.join(HERE, "web", "data", "cards.json")
RARITY = {1: "R", 2: "SR", 3: "SSR"}
LB_BASE = {1: 20, 2: 25, 3: 30}
LEVELS = [1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50]
TYPE_NAME = {"speed": "Speed", "stamina": "Stamina", "power": "Power", "guts": "Guts",
             "wit": "Wit", "friend": "Friend", "group": "Group"}
SIG_SIZE = 8            # portrait signature: 8x8 colour pixels
MATCH_DIST = 28         # mean colour difference (0-255) to call two pictures the same card
SAME_PICTURE = 20       # closer than this = the same unknown picture seen again

# Cards whose Global name differs from GameTora's: also found by these names.
ALSO_CALLED = {30137: "Progenitors and Guides"}

_cards: list | None = None
_by_id: dict = {}
source_note = ""


def have_file() -> bool:
    return os.path.exists(CARDS_FILE)


def download() -> str:
    """Build web/data/cards.json from GameTora (about 10 MB to fetch). Returns a note."""
    global _cards
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "build_cards", os.path.join(HERE, "web", "build_cards.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main()
    _cards = None
    cards()
    return source_note


def cards() -> list:
    global _cards, _by_id, source_note
    if _cards is None and not have_file():
        source_note = "The card list isn't downloaded yet."
        return []
    if _cards is None:
        try:
            with open(CARDS_FILE, encoding="utf-8") as f:
                d = json.load(f)
            _cards = d["cards"]
            source_note = f"Card data from GameTora.com, saved {d.get('saved', '?')}. {len(_cards)} cards."
        except (OSError, ValueError, KeyError):
            _cards = []
            source_note = "Couldn't load web/data/cards.json (the card list)."
        _by_id = {c["id"]: c for c in _cards}
    return _cards


def card(cid) -> dict | None:
    cards()
    return _by_id.get(int(cid)) if cid not in (None, "") else None


def search(query: str, kind: str = "", global_only: bool = True, skip=()) -> list:
    q = query.strip().lower()
    out = []
    for c in cards():
        if global_only and not c.get("gl"):
            continue
        if kind and c["ty"] != kind:
            continue
        if c["id"] in skip:
            continue
        if q and q not in (c["n"] + " " + c.get("t", "") + " "
                           + ALSO_CALLED.get(c["id"], "")).lower():
            continue
        out.append(c)
    return out


def label(c: dict | None) -> str:
    if not c:
        return "(card list not loaded)"
    return f"{c['n']} ({TYPE_NAME.get(c['ty'], c['ty'])} {RARITY.get(c['r'], '')})"


def level(c: dict, lb: int) -> int:
    return LB_BASE.get(c["r"], 30) + 5 * int(lb or 0)


def effect(c: dict, eid: int, lv: int) -> int:
    """GameTora lists each effect at levels 1,5,...,50; -1 = in between (straight line)."""
    row = c.get("e", {}).get(str(eid))
    v = 0
    if row:
        pts = [(LEVELS[i], x) for i, x in enumerate(row) if x != -1]
        if pts and lv >= pts[0][0]:
            v = pts[-1][1]
            for (a, x), (b, y) in zip(pts, pts[1:]):
                if a <= lv < b:
                    v = int(x + (y - x) * (lv - a) / (b - a))
                    break
    u = c.get("u")
    if u and lv >= u.get("lv", 99):
        for t, x in u.get("e", []):
            if str(t) == str(eid):
                v += x
    return v


def summary(c: dict, lb: int) -> str:
    lv = level(c, lb)
    parts = []
    for eid, name, unit in ((1, "Friendship", "%"), (8, "Training", "%"), (2, "Mood", "%"),
                            (19, "Specialty", ""), (18, "Hint rate", "%")):
        v = effect(c, eid, lv)
        if v:
            parts.append(f"{name} {v}{unit}")
    return f"Lv {lv}: " + (" · ".join(parts) or "no main effects at this level")


# ----------------------------------------------------------------- events
REWARD = {"sp": "Speed", "st": "Stamina", "po": "Power", "gu": "Guts", "in": "Wit",
          "5s": "All stats", "en": "Energy", "me": "Max energy", "mo": "Mood", "bo": "Bond",
          "pt": "Skill pts"}
EFFECT_KEY = {"sp": "speed", "st": "stamina", "po": "power", "gu": "guts", "in": "wit",
              "en": "energy", "mo": "mood", "bo": "bond", "pt": "skill"}


def _value(v) -> float:
    nums = []
    for x in str(v or "").split("/"):
        try:
            nums.append(float(x))
        except ValueError:
            pass
    return sum(nums) / len(nums) if nums else 0.0


def reward_text(r) -> str:
    code, v, ref = (list(r) + [None, None])[:3]
    if code == "sk":
        return f"Hint: {ref or 'a skill'} {v or ''}".strip()
    if code == "sr":
        return f"Random hint: {ref or 'a skill'}"
    if code == "sg":
        return f"Learns {ref or 'a skill'}"
    if code == "se":
        return "Status effect"
    if code == "he":
        return "Cures a status"
    return f"{REWARD.get(code, code)} {v or ''}".strip()


def choice_effects(rewards) -> dict:
    fx: dict = {}
    for r in rewards:
        code, v = r[0], r[1] if len(r) > 1 else None
        x = _value(v)
        if code in EFFECT_KEY:
            fx[EFFECT_KEY[code]] = fx.get(EFFECT_KEY[code], 0) + x
        elif code == "5s":
            for s in ("speed", "stamina", "power", "guts", "wit"):
                fx[s] = fx.get(s, 0) + x
        elif code in ("sk", "sr"):
            fx["hint"] = fx.get("hint", 0) + 1
        elif code == "sg":
            fx["hint"] = fx.get("hint", 0) + 2
    return fx


def event_name(c: dict, k: int) -> str:
    return f"Event {k + 1}"     # the data has no event titles ("ev" lists event skills)


def events_text(c: dict, score) -> list[str]:
    """Each event of a card, with the best choice right now marked.
    `score(effects) -> float` scores one choice."""
    lines = []
    for k, ev in enumerate(c.get("evs", [])):
        ch = ev.get("c", [])
        scores = [score(choice_effects(x.get("r", []))) for x in ch]
        best = scores.index(max(scores)) if len(ch) > 1 else -1
        lines.append(f"  {event_name(c, k)}")
        for i, x in enumerate(ch):
            what = ", ".join(reward_text(r) for r in x.get("r", [])) or "nothing listed"
            lines.append(f"    {'→ ' if i == best else '   '}{x.get('o', '')}: {what}"
                         + ("   ← best now" if i == best else ""))
    return lines


# ----------------------------------------------------------------- pictures
def signature(img) -> list[int]:
    """Colours of the face in the middle of a card's round portrait (the ring,
    the type icon and the hint mark at its edges are left out)."""
    w, h = img.size
    face = img.convert("RGB").crop((int(w * .25), int(h * .2), int(w * .75), int(h * .7)))
    face = face.resize((SIG_SIZE, SIG_SIZE))
    return [int(v) for v in face.tobytes()]


def distance(a, b) -> float:
    if not a or not b or len(a) != len(b):
        return 1e9
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def match(sig, deck: list, sigs: dict):
    """The deck card whose saved pictures are nearest, or None."""
    best, bd = None, MATCH_DIST
    for d in deck:
        for s in sigs.get(str(d["id"]), []):
            x = distance(sig, s)
            if x < bd:
                best, bd = d, x
    return best


def link(sigs: dict, cid, sig) -> None:
    lst = sigs.setdefault(str(cid), [])
    lst.append(list(sig))
    del lst[:-8]            # keep the last 8 pictures of each card
