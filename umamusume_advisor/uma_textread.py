#!/usr/bin/env python3
"""
Reading the game by its words (PC)
==================================

Instead of reading many small boxes, this reads ALL the text on the training
screen in one go and picks out each value by where it sits next to words the
screen always shows:

  "Speed Stamina Power Guts Wit Skill Pts"   the stat row: the numbers right
                                             under these words are your stats,
                                             every "+NN" above them is a gain
                                             (both rows of "+" are added up)
  "Failure" / "NN%"                          failure rate; where this bubble is
                                             tells which training is selected
  "Classic Year Early Apr", "GREAT", "Energy"

Pictures without words are read by colour:
  the energy bar, the support cards' bond bars and rainbow rings, and in
  Grandmasters the fragment gems on the buttons, the 8 fragment slots and the
  faded preview of what the selected training would add (1 or 2 = "x2").

learn_layout() works out where things are once (uma_autosetup.py saves it);
read_text() then reads a screenshot with it. Tuned on real Global screenshots.
"""

from __future__ import annotations

import re
import statistics

import numpy as np

import uma_deck as deck
from PIL import Image

import uma_screen as scr

STATS = scr.STATS
STAT_WORDS = {
    "speed": ("speed", "spd"),
    "stamina": ("stamina", "sta"),
    "power": ("power", "pow"),
    "guts": ("guts",),
    "wit": ("wit", "wisdom", "int"),
}
WORD_TO_STAT = {w: s for s, ws in STAT_WORDS.items() for w in ws}
MOOD_WORDS = ("great", "good", "normal", "bad", "awful")
DATE_RE = re.compile(r"(junior|classic|senior)\s*year|pre-?debut|finale", re.I)


# --------------------------------------------------------------------------- #
# Text
# --------------------------------------------------------------------------- #

def read_all_text(img: Image.Image, offset=(0, 0)) -> list[dict]:
    """Every piece of text with its box: {'t','x0','y0','x1','y1','xc','yc','w','h'}."""
    scr.ocr(Image.new("RGB", (8, 8)))          # make sure the engine is loaded
    res = scr._ENGINE(np.array(img.convert("RGB")), use_det=True, use_cls=False, use_rec=True)
    boxes, txts = getattr(res, "boxes", None), getattr(res, "txts", None)
    if boxes is None or txts is None:
        return []
    ox, oy = offset
    out = []
    for box, txt in zip(boxes, txts):
        if not txt or not txt.strip():
            continue
        b = np.array(box)
        x0, y0 = float(b[:, 0].min()) + ox, float(b[:, 1].min()) + oy
        x1, y1 = float(b[:, 0].max()) + ox, float(b[:, 1].max()) + oy
        out.append({"t": txt.strip(), "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                    "xc": (x0 + x1) / 2, "yc": (y0 + y1) / 2, "w": x1 - x0, "h": y1 - y0})
    return out


def _letters(t: str) -> str:
    return re.sub(r"[^a-z]", "", t.lower())


def stat_word(item) -> str | None:
    """'Speed' -> 'speed'. Only whole words, so 'Speed Lvl 2' doesn't count."""
    return WORD_TO_STAT.get(_letters(item["t"]))


def number(item) -> int | None:
    """'258' or 'E258' -> 258. '/1500' (the stat cap) -> None."""
    t = item["t"].replace(" ", "")
    if t.startswith("/"):
        return None
    m = re.fullmatch(r"[A-Za-z+]{0,2}(\d{2,4})", t)
    return int(m.group(1)) if m else None


def plus(item) -> int | None:
    """'+19' -> 19."""
    m = re.fullmatch(r"\+(\d{1,3})", item["t"].replace(" ", ""))
    return int(m.group(1)) if m else None


# --------------------------------------------------------------------------- #
# Learning where things are (once)
# --------------------------------------------------------------------------- #

def learn_layout(img: Image.Image, items: list[dict] | None = None) -> tuple[dict | None, list[str]]:
    """Positions of the screen's parts, as fractions of the image. None if the
    stat row can't be found (not on the training screen)."""
    W, H = img.size
    items = read_all_text(img) if items is None else items
    notes: list[str] = []

    # The stat row: stat words with a number right under them. (The same words
    # also label the training buttons, which have no numbers under them.)
    nums = [it for it in items if number(it) is not None]
    pairs = {}
    for it in items:
        s = stat_word(it)
        if not s:
            continue
        under = [n for n in nums if it["x0"] - it["h"] < n["xc"] < it["x1"] + it["h"]
                 and 0 < n["yc"] - it["yc"] < it["h"] * 3]
        if under:
            n = min(under, key=lambda n: n["yc"] - it["yc"])
            if s not in pairs or n["yc"] - it["yc"] < pairs[s][1]["yc"] - pairs[s][0]["yc"]:
                pairs[s] = (it, n)
    if len(pairs) < 3:
        return None, ["Couldn't find the Speed/Stamina/Power/Guts/Wit numbers. Open the "
                      "Training screen and tap one training."]
    label_y = statistics.median(l["yc"] for l, _ in pairs.values())
    row_y = statistics.median(n["yc"] for _, n in pairs.values())
    row_h = statistics.median(n["h"] for _, n in pairs.values())
    xs = {s: n["xc"] for s, (_, n) in pairs.items()}
    known = sorted((STATS.index(s), x) for s, x in xs.items())
    col = statistics.median((b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(known, known[1:]))
    for k, s in enumerate(STATS):                     # fill in any column it missed
        if s not in xs:
            i, x = min(known, key=lambda p: abs(p[0] - k))
            xs[s] = x + (k - i) * col
    skill = next((it for it in items if "skill" in it["t"].lower()
                  and abs(it["yc"] - label_y) < row_h * 1.5), None)
    skill_x = skill["xc"] if skill else xs["wit"] + col

    # Training buttons: the stat words below the stat row.
    buttons = {}
    for it in items:
        s = stat_word(it)
        if s and it["yc"] > row_y + row_h * 2.5:
            if s not in buttons or it["yc"] > buttons[s]["yc"]:   # resting, not raised
                buttons[s] = it
    if len(buttons) >= 3:
        bk = sorted((STATS.index(s), it["xc"]) for s, it in buttons.items())
        bcol = statistics.median((b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(bk, bk[1:]))
        bx = {s: it["xc"] for s, it in buttons.items()}
        for k, s in enumerate(STATS):
            if s not in bx:
                i, x = min(bk, key=lambda p: abs(p[0] - k))
                bx[s] = x + (k - i) * bcol
        button_y = max(it["y0"] for it in buttons.values())
        button_h = statistics.median(it["h"] for it in buttons.values())
    else:
        bx, button_y, button_h = None, None, None
        notes.append("training buttons: not found (the selected training is guessed from its gains)")

    layout = {"cols": {s: xs[s] / W for s in STATS}, "skill_x": skill_x / W,
              "label_y": label_y / H, "row_y": row_y / H, "row_h": row_h / H, "col": col / W}
    if bx:
        layout.update(buttons={s: bx[s] / W for s in STATS}, button_y=button_y / H,
                      button_h=button_h / H)

    # Energy bar: right of the word "Energy", stopping before the mood button.
    en = next((it for it in items if _letters(it["t"]) in ("energy", "hp")), None)
    mood = next((it for it in items if _letters(it["t"]) in MOOD_WORDS
                 or any(_letters(it["t"]).endswith(m) for m in MOOD_WORDS)), None)
    if en:
        x1 = en["x1"] + en["w"] * 6
        if mood and abs(mood["yc"] - en["yc"]) < en["h"] * 2 and mood["x0"] > en["x1"]:
            x1 = mood["x0"] - mood["h"] * 1.3      # the mood's arrow sits left of the word
        layout["energy"] = [en["x1"] / W, (en["yc"] - en["h"] * .35) / H,
                            x1 / W, (en["yc"] + en["h"] * .35) / H]
    else:
        notes.append("energy: no 'Energy' label found")
    if not any(DATE_RE.search(it["t"]) for it in items):
        notes.append("date: no 'Junior/Classic/Senior Year' text found")
    if not mood:
        notes.append("mood: no GREAT/GOOD/NORMAL/BAD/AWFUL found")

    # Grandmasters: the 2x4 fragment grid under the word "Fragments".
    fl = next((it for it in items if _letters(it["t"]) == "fragments"), None)
    if fl:
        below = [it for it in items if it["y0"] > fl["y1"] + fl["h"] * 2
                 and abs(it["xc"] - fl["xc"]) < fl["w"]]
        bottom = min((it["y0"] for it in below), default=fl["y1"] + fl["w"] * 2.1)
        layout["frags"] = [(fl["x0"]) / W, (fl["y1"] + 1) / H,
                           (fl["x1"]) / W, (bottom - fl["h"] * .2) / H]

    # Support cards: a column right of the stat row, above it.
    top = en["y0"] if en else 0
    # (Measured on real screenshots: the bars run from 0.69 to 1.38 columns right of "Skill Pts".)
    layout["cards"] = [(skill_x + col * .45) / W, top / H,
                       min(W, skill_x + col * 1.75) / W, (label_y - row_h * 4.5) / H]

    # Only read this part of the window from now on (faster, and ignores the log panel).
    keep = [it for it in items if min(xs.values()) - col * 2.5 < it["xc"] < skill_x + col * 2.2]
    x0 = max(0, min(it["x0"] for it in keep) - row_h)
    x1 = min(W, max(max(it["x1"] for it in keep), skill_x + col * 2.2) + row_h)
    y0 = max(0, min(it["y0"] for it in keep) - row_h)
    y1 = min(H, max(it["y1"] for it in keep) + row_h)
    layout["ui"] = [x0 / W, y0 / H, x1 / W, y1 / H]
    return layout, notes


# --------------------------------------------------------------------------- #
# Reading a screenshot with the layout
# --------------------------------------------------------------------------- #

def _px(layout, W, H):
    """The layout in pixels for an image of this size."""
    L = {"cols": {s: x * W for s, x in layout["cols"].items()}, "skill_x": layout["skill_x"] * W,
         "label_y": layout["label_y"] * H, "row_y": layout["row_y"] * H,
         "row_h": layout["row_h"] * H, "col": layout["col"] * W}
    if "buttons" in layout:
        L["buttons"] = {s: x * W for s, x in layout["buttons"].items()}
        L["button_y"], L["button_h"] = layout["button_y"] * H, layout["button_h"] * H
    for k in ("energy", "frags", "cards", "ui"):
        if k in layout:
            a, b, c, d = layout[k]
            L[k] = [a * W, b * H, c * W, d * H]
    return L


def read_text(game: Image.Image, layout: dict, raw: dict | None = None) -> dict:
    """Read a screenshot of the game window. Same result shape as uma_screen.read_screen."""
    W, H = game.size
    L = _px(layout, W, H)
    ux0, uy0, ux1, uy1 = (int(v) for v in L.get("ui", [0, 0, W, H]))
    items = read_all_text(game.crop((ux0, uy0, ux1, uy1)), offset=(ux0, uy0))
    if raw is not None:
        raw["text"] = " | ".join(it["t"] for it in sorted(items, key=lambda i: (round(i["yc"] / 8), i["xc"])))
    out: dict = {"stats": {}, "gains": {s: 0 for s in STATS}, "cards": []}
    out["gains"]["skill"] = 0
    rh, col = L["row_h"], L["col"]

    date = next((it for it in items if DATE_RE.search(it["t"])), None)
    out["turn"] = scr.parse_turn(date["t"]) if date else None
    mood = next((it for it in items if any(_letters(it["t"]).endswith(m) for m in MOOD_WORDS)), None)
    out["mood"] = scr.parse_mood(mood["t"]) if mood else None
    if "energy" in L:
        out["energy"] = energy_from_bar(game.crop(tuple(int(v) for v in L["energy"])))

    # Stats: numbers on the stat row, by column.
    best = {}
    for it in items:
        n = number(it)
        if n is None or abs(it["yc"] - L["row_y"]) > rh * .55 or n > 2000:
            continue
        s, x = min(L["cols"].items(), key=lambda p: abs(p[1] - it["xc"]))
        d = abs(x - it["xc"])
        if d < col * .5 and (s not in best or d < best[s][0]):
            best[s] = (d, n)
    out["stats"] = {s: n for s, (_, n) in best.items()}
    # The text finder now and then skips a number: read that spot directly.
    for s, x in L["cols"].items():
        if s in out["stats"]:
            continue
        t = scr.ocr(game.crop((int(x - col * .42), int(L["row_y"] - rh * .55),
                               int(x + col * .42), int(L["row_y"] + rh * .55))))
        m = re.search(r"(\d{2,4})", t.replace("O", "0").replace("o", "0"))
        if m and int(m.group(1)) <= 2000:
            out["stats"][s] = int(m.group(1))
            if raw is not None:
                raw[f"stat_{s}"] = f"{m.group(1)} (read directly)"

    # Gains: every "+NN" above the stat row, added up per column (Grandmasters
    # shows two rows: the bubble above is an extra bonus on top of the gain).
    targets = dict(L["cols"], skill=L["skill_x"])
    low_y = L["label_y"] - rh * .6                 # the row right above the stat words
    bub_y = L["label_y"] - rh * 1.75               # the bonus bubbles above that
    low = {s: None for s in targets}
    wide = {s: False for s in targets}             # box wide enough for 2 digits
    bub = {s: None for s in targets}
    for it in items:
        if not (L["label_y"] - rh * 5 < it["yc"] < L["label_y"] + rh * .3):
            continue
        s, x = min(targets.items(), key=lambda p: abs(p[1] - it["xc"]))
        g = plus(it)
        if g is None or abs(x - it["xc"]) >= col * .6:
            continue
        if abs(it["yc"] - low_y) < rh * .45:
            if low[s] is None or g > low[s]:
                low[s], wide[s] = g, it["w"] / max(1, it["h"]) > 1.85
        else:
            bub[s] = (bub[s] or 0) + bubble_value(game, it, g)
    # The text finder sometimes skips a small "+9" or a whole bubble, or drops a digit
    # ("+1" for "+10"), so read each spot directly too.
    for s, x in targets.items():
        lo = _settle(low[s], _direct_reads(game, x, low_y, col, rh, low=True), wide[s])
        bu = bub[s] if bub[s] is not None else _settle(None, _direct_reads(game, x, bub_y, col, rh, low=False))
        out["gains"][s] = (lo or 0) + (bu or 0)
        if raw is not None and lo != low[s]:
            raw[f"gain_{s}"] = f"+{lo} (read directly; text finder had {low[s]})"
        if raw is not None and bu and bub[s] is None:
            raw[f"bonus_{s}"] = f"+{bu} (read directly)"

    # Failure: the "NN%" next to the word Failure. Where it is = which training is selected.
    fail_word = next((it for it in items if "fail" in it["t"].lower()), None)
    pct = [it for it in items if re.search(r"\d{1,3}\s*%", it["t"])
           and it["yc"] > L["label_y"]]
    if fail_word:
        pct.sort(key=lambda it: abs(it["xc"] - fail_word["xc"]) + abs(it["yc"] - fail_word["yc"]))
    out["fail"] = scr.parse_fail(pct[0]["t"]) if pct else (
        scr.parse_fail(fail_word["t"]) if fail_word and "%" in fail_word["t"] else None)
    where = pct[0] if pct else fail_word
    if where is not None and "buttons" in L:
        out["training"] = min(L["buttons"], key=lambda s: abs(L["buttons"][s] - where["xc"]))
    else:
        out["training"] = scr.infer_training(out["gains"])

    if "cards" in L:
        out["cards"] = read_cards(game, L["cards"])
    if "frags" in L:
        out["gm"] = read_fragments(game, L, items)
        # The selected button is raised and its gem sits under the Failure bubble:
        # don't trust what's there (the preview slots show its colour instead).
        if out["training"] in out["gm"]["icons"]:
            out["gm"]["icons"][out["training"]]["colour"] = ""
    return out


def _direct_reads(game: Image.Image, x: float, y: float, col: float, rh: float, low: bool) -> list[int]:
    """Read "+NN" in a few slightly different boxes around (x, y). Only "+" followed by
    digits counts (empty spots read as "1+", "WL"...)."""
    # The gain row's boxes start a little low so the bubble just above isn't read with it.
    shapes = ((.55, .35, .5), (.62, .3, .55), (.7, .25, .6)) if low else ((.6, .6, .6), (.7, .7, .7))
    reads = []
    for k, top, bot in shapes:
        t = scr.ocr(game.crop((int(x - col * k), int(y - rh * top), int(x + col * k), int(y + rh * bot))))
        m = re.search(r"\+\s*(\d{1,3})", t)
        if m and "MAX" not in t.upper() and int(m.group(1)) < 100:
            reads.append(int(m.group(1)))
    return reads


def _settle(found: int | None, reads: list[int], wide: bool = False) -> int | None:
    """Combine the text finder's number with direct reads. Misreads add stray marks
    ("+107"), so among direct reads the smallest wins. The text finder's number is
    only replaced when it's one digit in a box wide enough for two ("+1" for "+10")
    and every direct read agrees on the two-digit number."""
    if found is None:
        return min(reads) if reads else None
    if wide and found < 10 and len(reads) >= 2 and len(set(reads)) == 1 and reads[0] // 10 == found:
        return reads[0]
    return found


def bubble_value(game: Image.Image, item: dict, value: int) -> int:
    """Check a bonus bubble's number by reading its box again. The bubble's little
    sparkle can read as an extra "1" ("+11" for "+1")."""
    t = scr.ocr(game.crop((int(item["x0"]), int(item["y0"]), int(item["x1"]), int(item["y1"]))))
    m = re.search(r"\+\s*(\d{1,3})", t)
    if m:
        return min(value, int(m.group(1)))
    if value >= 10 and str(value).endswith("1"):
        return value // 10
    return value


def energy_from_bar(img: Image.Image) -> int | None:
    """Coloured part vs grey part of the energy bar, along its middle row."""
    a = np.array(img.convert("RGB"))
    if a.size == 0:
        return None
    row = a[a.shape[0] // 2: a.shape[0] // 2 + 1]
    hue, sat, val = scr._hsv(row)
    filled = (sat > .3) & (val > .4)
    empty = (sat < .15) & (val > .3) & (val < .7)
    idx = np.nonzero(filled)[0]
    if idx.size == 0:
        return 0
    x = idx[0]
    f = 0
    while x < len(filled) and filled[x]:
        f, x = f + 1, x + 1
    e, gap = 0, 0
    while x < len(filled) and gap <= 2:
        if empty[x]:
            e, gap = e + 1 + gap, 0
        elif filled[x] and e == 0:
            f, gap = f + 1 + gap, 0
        else:
            gap += 1
        x += 1
    return int(round(100 * f / max(1, f + e)))


# --------------------------------------------------------------------------- #
# Colour parts
# --------------------------------------------------------------------------- #

def _hsv2d(a):
    hue, sat, val = scr._hsv(a)
    shp = a.shape[:2]
    return hue.reshape(shp), sat.reshape(shp), val.reshape(shp)


def gem_colour(img: Image.Image, box) -> str:
    """Colour of a Grandmasters fragment gem in this box: bright red, gold or deep blue.
    (The light-blue buttons and darker clothes behind it are left out.)"""
    a = np.array(img.crop(tuple(int(v) for v in box)).convert("RGB"))
    if a.size == 0:
        return ""
    hue, sat, val = _hsv2d(a)
    ok = (sat > .45) & (val > .84)
    n = {"red": int((ok & ((hue < 15) | (hue > 338))).sum()),
         "yellow": int((ok & (hue >= 33) & (hue <= 60)).sum()),
         "blue": int((ok & (hue >= 220) & (hue <= 252)).sum())}
    best = max(n, key=n.get)
    second = sorted(n.values())[-2]
    side = min(a.shape[:2])
    if n[best] < .06 * side * side or n[best] < 1.4 * second:
        return ""
    return best


def slot_state(cell: np.ndarray) -> tuple[str, str]:
    """('held', colour) for a fragment, ('preview', colour or '') for a faded one,
    ('empty', '') for an empty grey slot."""
    hue, sat, val = _hsv2d(cell)
    ok = (sat > .45) & (val > .4)
    n = {"red": (ok & ((hue < 15) | (hue > 340))).mean(),
         "yellow": (ok & (hue >= 33) & (hue <= 65)).mean(),
         "blue": (ok & (hue >= 200) & (hue <= 250)).mean()}
    best = max(n, key=n.get)
    if n[best] >= .08:
        return "held", best
    if np.median(val) > .95:                    # faded preview: almost white
        tint = sat > .12
        if tint.mean() > .1:
            h = float(np.median(hue[tint]))
            return "preview", ("red" if h < 15 or h > 330 else "yellow" if 25 <= h <= 70
                               else "blue" if 180 <= h <= 260 else "")
        return "preview", "blue"                # blue previews are nearly white
    return "empty", ""


def read_fragments(game: Image.Image, L: dict, items: list[dict]) -> dict:
    """The 8 slots (held colours in order), the faded preview of the selected
    training, and the gem colour on each training button."""
    x0, y0, x1, y1 = L["frags"]
    cw, ch = (x1 - x0) / 2, (y1 - y0) / 4
    a = np.array(game.convert("RGB"))
    slots, preview, pcol = [], 0, ""
    for i in range(8):
        r, c = divmod(i, 2)
        m = min(cw, ch) * .12
        cell = a[int(y0 + r * ch + m): int(y0 + (r + 1) * ch - m),
                 int(x0 + c * cw + m): int(x0 + (c + 1) * cw - m)]
        state, colour = slot_state(cell) if cell.size else ("empty", "")
        if state == "held" and preview == 0:
            slots.append(colour)
        else:
            slots.append("")
            if state == "preview":
                preview += 1
                pcol = pcol or colour
    icons = {}
    if "buttons" in L:
        for s, bx in L["buttons"].items():
            # The button's word in this frame (the selected button is raised).
            word = [it for it in items if stat_word(it) == s and it["yc"] > L["row_y"] + L["row_h"] * 2.5
                    and abs(it["xc"] - bx) < L["col"] * .7]
            if word:
                w = max(word, key=lambda it: it["yc"])
                lx, ly, h = w["x0"], w["y0"], w["h"]
            else:
                h = L["button_h"]
                lx, ly = bx - h * 1.2, L["button_y"]
            icons[s] = {"colour": gem_colour(game, (lx - 1.1 * h, ly - 2.8 * h, lx + 1.6 * h, ly - .2 * h)),
                        "x2": False}
    return {"icons": icons, "slots": slots, "preview": {"count": preview, "colour": pcol}}


def _runs(mask_row: np.ndarray, gap: int = 2):
    """(start, end) of runs of True, allowing small gaps (the bar's segment lines)."""
    out, start, last = [], None, None
    for x, v in enumerate(mask_row):
        if v:
            if start is None or x - last > gap + 1:
                if start is not None:
                    out.append((start, last + 1))
                start = x
            last = x
    if start is not None:
        out.append((start, last + 1))
    return out


def _segment_lines(v: np.ndarray) -> int:
    """How many lighter lines cross this strip of a bar (5 segments = 4 lines)."""
    if v.size < 5:
        return 0
    light = v > np.median(v) + .08
    return int(np.sum(light[1:] & ~light[:-1]))


def read_cards(game: Image.Image, box) -> list[dict]:
    """Support cards from their bond bars: 5 small segments under each portrait,
    coloured when filled (orange = bond maxed), grey when empty. A ring of many
    colours round the portrait = rainbow (friendship) training."""
    bx0, by0, bx1, by1 = (int(v) for v in box)
    a = np.array(game.crop((bx0, by0, bx1, by1)).convert("RGB"))
    if a.size == 0:
        return []
    hue, sat, val = _hsv2d(a)
    w = a.shape[1]
    # Bars start a little in from the left of this box and are about half its width.
    colour = (sat > .4) & (val > .55) & (((hue >= 15) & (hue <= 50)) | ((hue >= 70) & (hue <= 160))
                                         | ((hue >= 180) & (hue <= 230)))
    grey = (sat < .12) & (val > .35) & (val < .65)
    kind, spans = [], []                            # per row: 'c' coloured bar, 'g' grey bar, ''
    for y in range(a.shape[0]):
        k, span = "", None
        # A filled bar: a coloured run starting at the bar's spot (its grey empty end may
        # run on into grey background, so only the coloured part is measured). One or two
        # filled segments are short, so then the grey empty segments must follow it.
        for x0, x1 in _runs(colour[y]):
            if not (.08 * w <= x0 <= .34 * w and x1 - x0 <= .68 * w):
                continue
            after = next((g for g in _runs(grey[y]) if 0 <= g[0] - x1 <= 3), None)
            if x1 - x0 >= .14 * w or (x1 - x0 >= 4 and after and after[1] - after[0] >= .2 * w):
                k, span = "c", (x0, x1)
        # An empty bar: all grey and the right length.
        if not k:
            for x0, x1 in _runs(grey[y], gap=6):     # empty segments have lighter specks
                if .08 * w <= x0 <= .34 * w and .4 * w <= x1 - x0 <= .68 * w:
                    k, span = "g", (x0, x1)
        kind.append(k)
        spans.append(span)
    thin = max(4, int(w * .1))
    cards, y = [], 0
    while y < len(kind):
        if not kind[y]:
            y += 1
            continue
        s = y
        while y < len(kind) and kind[y]:
            y += 1
        if "c" in kind[s:y]:
            rows = [r for r in range(s, y) if kind[r] == "c"]
        else:
            rows = list(range(s, y))
            x0, x1 = spans[rows[len(rows) // 2]]
            edge = [r for r in (s - 2, s - 1, y, y + 1) if 0 <= r < len(kind)]
            if any(grey[r, x0:x1].mean() > .4 for r in edge):
                continue                            # part of a bigger grey area, not a bar
        # A bar is a few rows thick with the same length on each row
        # (not a single line, a pole, or a sloping roof edge).
        lengths = [spans[r][1] - spans[r][0] for r in rows]
        steady = [r for r, n in zip(rows, lengths) if n >= .7 * max(lengths)]
        if len(steady) < 3 or len(rows) > thin:
            continue
        rows = steady
        # Flat like a bar, not a square badge: the colour's full height at that spot
        # must be small next to its length.
        x0, x1 = spans[rows[len(rows) // 2]]
        tall = colour[:, x0:x1].sum(axis=1) >= 2 if "c" in kind[s:y] else grey[:, x0:x1].mean(axis=1) > .5
        top_r = bot_r = rows[len(rows) // 2]
        while top_r > 0 and tall[top_r - 1]:
            top_r -= 1
        while bot_r < len(tall) - 1 and tall[bot_r + 1]:
            bot_r += 1
        if bot_r - top_r + 1 > .35 * (x1 - x0):
            continue
        r = slice(rows[0], rows[-1] + 1)
        c = colour[r]
        orange = c & (hue[r] >= 15) & (hue[r] <= 50)
        bonded = c.sum() > 0 and orange.sum() > .6 * c.sum()
        ph = int(w * .5)                            # the portrait above the bar
        top = max(0, rows[0] - ph)
        ring = (sat[top:rows[0]] > .5) & (val[top:rows[0]] > .7)
        bins = np.bincount((hue[top:rows[0]][ring] // 60).astype(int) % 6, minlength=6)
        rainbow = ring.sum() > 30 and int((bins > ring.sum() * .05).sum()) >= 5
        # The round portrait sits on the bar, about as wide as the whole bar.
        bar = .55 * w
        d = 1.12 * bar
        cx, cy = bx0 + x0 + bar / 2, by0 + rows[0] - .55 * d
        img = game.crop((int(cx - d / 2), int(cy - d / 2), int(cx + d / 2), int(cy + d / 2)))
        cards.append({"present": True, "bonded": bool(bonded or rainbow), "hint": False,
                      "rainbow": bool(rainbow), "img": img, "sig": deck.signature(img)})
    return cards


# --------------------------------------------------------------- Insight Tree
LEVEL = re.compile(r"^l\s*[vu][l1i|]?\s*(\d)$")


def read_insight(img: Image.Image, items=None) -> dict | None:
    """Grandmasters' Insight Tree window: each goddess's Insight Level, e.g.
    {"red": 3, "blue": 2, "yellow": 0}. Each goddess has a badge under her
    picture, "Lvl N" or "Unobtained", in her colour. None if it isn't showing."""
    if items is None:
        items = read_all_text(img)
    if not any(_letters(it["t"]) == "insighttree" for it in items):
        return None
    badges = []
    for it in items:
        t = it["t"].strip().lower()
        m = LEVEL.match(t)
        if m or _letters(t) == "unobtained":
            badges.append((it, int(m.group(1)) if m else 0))
    if not badges:
        return None
    badges = [b for b in badges if abs(b[0]["yc"] - badges[0][0]["yc"]) < badges[0][0]["h"]]
    badges.sort(key=lambda b: b[0]["xc"])
    a = np.array(img.convert("RGB"))
    out, unknown = {}, []
    for it, lv in badges:
        x0, y0 = max(0, int(it["x0"] - 8)), max(0, int(it["y0"] - 2))
        hue, sat, val = _hsv2d(a[y0:int(it["y1"] + 2), x0:int(it["x1"] + 8)])
        m = (sat > .45) & (val > .3)
        col = None
        if lv and m.sum() > 20:          # "Unobtained" badges may all look alike: no colour
            h = float(np.median(hue[m]))
            col = "red" if h < 33 or h > 330 else "yellow" if h < 70 else \
                "blue" if 180 <= h <= 270 else None
        if col and col not in out:
            out[col] = lv
        else:
            unknown.append(lv)
    # The rest by where they sit: Byerley Turk, Darley Arabian, Godolphin Barb.
    for lv, col in zip(unknown, [c for c in ("yellow", "red", "blue") if c not in out]):
        out[col] = lv
    return out if len(out) == 3 else None


# ------------------------------------------------------- Recreation (card outings)
PROGRESS = re.compile(r"(\d+)\s*/\s*(\d+)")


def _outing_name(items, p) -> str:
    """The card's name: the first text on the row just above `p`, at the left."""
    h = p["h"]
    above = [it for it in items if 0.6 * h < p["yc"] - it["yc"] < 3.5 * h
             and _letters(it["t"]) not in ("friendshipgauge", "max", "")
             and abs(it["x0"] - p["x0"]) < 6 * h]
    if not above:
        return "support card"
    name = min(above, key=lambda it: it["x0"])["t"]
    return re.split(r"\s+friendship", name, flags=re.I)[0].strip()


def _chevrons(a, p) -> tuple[int, int]:
    """Outing steps drawn as arrows after "Event Progress": (coloured, all)."""
    h = int(p["h"])
    y0, y1 = max(0, int(p["y0"] - .5 * h)), int(p["y1"] + .5 * h)
    x0 = int(p["x1"] + 2)
    band = a[y0:y1, x0:x0 + 14 * h]
    if band.size == 0:
        return 0, 0
    hue, sat, val = _hsv2d(band)
    mark = (val < .93) | (sat > .2)
    cols = mark.mean(axis=0) > .35
    runs = _runs(cols)
    # Skip the end of the "Event Progress" pill (touching the start), then count
    # arrow-sized shapes until a long empty stretch.
    if runs and runs[0][0] <= 2:
        runs = runs[1:]
    done = total = 0
    last = None
    for r0, r1 in runs:
        if last is not None and r0 - last > 3 * h:
            break
        if .6 * h <= r1 - r0 <= 2.2 * h:
            total += 1
            if (sat[:, r0:r1] > .35).mean() > .15:
                done += 1
            last = r1
    return done, total


def read_outings(items, img=None) -> list[dict] | None:
    """Card outings, from either Recreation window. None if neither is showing.
    * "Recreation": each card with "Group/Friend Event Progress 3/4".
    * "Choose Recreation Partner" (a group card's partners): each partner shows
      "Event Complete!" or arrows, one per outing left (coloured = done).
    Each card: {"name", "done", "total"} and, from the partner window, "left"."""
    letters = [_letters(it["t"]) for it in items]
    if "cancel" not in letters:
        return None
    if "chooserecreationpartner" in letters:
        if img is None:
            return None
        a = np.array(img.convert("RGB"))
        out = []
        for p in items:
            if _letters(p["t"]) != "eventprogress":
                continue
            if any("eventcomplete" in _letters(it["t"]) and abs(it["yc"] - p["yc"]) < p["h"]
                   for it in items):
                continue
            done, total = _chevrons(a, p)
            if total:
                out.append({"name": _outing_name(items, p), "done": done, "total": total,
                            "left": total - done, "partner": True})
        return out
    if "recreation" not in letters:
        return None
    out = []
    for p in items:
        if "eventprogress" not in _letters(p["t"]):
            continue
        h = p["h"]
        m = PROGRESS.search(p["t"])
        if not m:
            nums = [it for it in items if abs(it["yc"] - p["yc"]) < h and it["x0"] > p["x0"]
                    and PROGRESS.search(it["t"])]
            m = PROGRESS.search(nums[0]["t"]) if nums else None
        if not m:
            continue
        done, total = int(m.group(1)), int(m.group(2))
        if 0 < total <= 10 and done <= total:
            out.append({"name": _outing_name(items, p), "done": done, "total": total})
    return out
