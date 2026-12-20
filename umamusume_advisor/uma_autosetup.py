#!/usr/bin/env python3
"""
Find the boxes automatically
============================

Instead of drawing boxes by hand, this reads ALL the text on the training
screen once and works out where everything is from the words it finds:

  date         "Classic Year Early Apr"
  mood         GREAT / GOOD / NORMAL / BAD / AWFUL
  energy bar   to the right of the word "Energy"
  stats        the numbers under "Speed", "Stamina", "Power", "Guts", "Wit"
  gains        the "+NN" numbers (so have one training selected)
  skill gain   the "+NN" next to "Skill Pts"
  failure      the row where "Failure NN%" appears
  card slots   the coloured bond bars down the side

Grandmasters fragment boxes can't be found this way: draw just those by hand.

    python uma_autosetup.py            # look at the screen now and save regions.json
    python uma_autosetup.py shot.png   # use a saved screenshot instead
"""

from __future__ import annotations

import json
import os
import re
import statistics
import sys

import numpy as np
from PIL import Image

import uma_screen as scr

STAT_WORDS = {
    "speed": ("speed", "spd"),
    "stamina": ("stamina", "sta"),
    "power": ("power", "pow"),
    "guts": ("guts",),
    "wit": ("wit", "wisdom", "int"),
}
MOOD_WORDS = ("great", "good", "normal", "bad", "awful")


# --------------------------------------------------------------------------- #
# Finding the game
# --------------------------------------------------------------------------- #

def find_game_window(title_part: str = "umamusume"):
    """Windows only: [x, y, w, h] of the game's window (inside its frame), else None."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    try:   # real pixel positions even with display scaling (125%, 150%...)
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if title_part in buf.value.lower().replace(" ", ""):
                found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    for hwnd in found:
        r = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(r))
        pt = wintypes.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(pt))
        if r.right > 200 and r.bottom > 200:
            return [pt.x, pt.y, r.right, r.bottom]
    return None


def monitors():
    """[x, y, w, h] of every monitor."""
    import mss
    with mss.mss() as sct:
        return [[m["left"], m["top"], m["width"], m["height"]] for m in sct.monitors[1:]]


# --------------------------------------------------------------------------- #
# Reading every word on the screen
# --------------------------------------------------------------------------- #

def read_all_text(img: Image.Image) -> list[dict]:
    """Every piece of text with its box: {'t': text, 'x0','y0','x1','y1','xc','yc','h','w'}."""
    scr.ocr(Image.new("RGB", (8, 8)))          # make sure the engine is loaded
    res = scr._ENGINE(np.array(img.convert("RGB")), use_det=True, use_cls=False, use_rec=True)
    out = []
    boxes = getattr(res, "boxes", None)
    txts = getattr(res, "txts", None)
    if boxes is None or txts is None:
        return []
    for box, txt in zip(boxes, txts):
        if not txt:
            continue
        b = np.array(box)
        x0, y0 = float(b[:, 0].min()), float(b[:, 1].min())
        x1, y1 = float(b[:, 0].max()), float(b[:, 1].max())
        out.append({"t": txt.strip(), "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                    "xc": (x0 + x1) / 2, "yc": (y0 + y1) / 2, "w": x1 - x0, "h": y1 - y0})
    return out


def _has_word(item, words):
    return any(re.sub(r"[^a-z]", "", w) in words for w in item["t"].lower().split())


def _word(item, words):
    t = re.sub(r"[^a-z]", "", item["t"].lower())
    return t in words


# --------------------------------------------------------------------------- #
# Working out the boxes
# --------------------------------------------------------------------------- #

def locate(img: Image.Image, items: list[dict] | None = None) -> tuple[dict, list[str]]:
    """Regions (as fractions of img) found from the text, and notes on what's missing."""
    W, H = img.size
    items = read_all_text(img) if items is None else items
    px: dict = {}          # name -> [x0, y0, x1, y1] in pixels
    notes: list[str] = []

    def box(x0, y0, x1, y1):
        return [max(0, x0), max(0, y0), min(W, x1), min(H, y1)]

    # Date: "Classic Year Early Apr". Leave room for longer month names.
    for it in items:
        t = it["t"].lower()
        if re.search(r"(junior|classic|senior)\s*year|pre-?debut|finale", t):
            px["date"] = box(it["x0"] - it["h"] * .3, it["y0"] - it["h"] * .3,
                             it["x1"] + it["w"] * .35, it["y1"] + it["h"] * .3)
            break
    else:
        notes.append("date: no 'Junior/Classic/Senior Year' text found")

    # Mood word. Make the box wide enough for NORMAL even if it says BAD now.
    mood = next((it for it in items if _word(it, MOOD_WORDS)), None)
    if mood:
        half = max(mood["w"], mood["h"] * 4.2) / 2 + mood["h"] * .2
        px["mood"] = box(mood["xc"] - half, mood["y0"] - mood["h"] * .3,
                         mood["xc"] + half, mood["y1"] + mood["h"] * .3)
    else:
        notes.append("mood: no GREAT/GOOD/NORMAL/BAD/AWFUL text found")

    # Energy bar: right of the word "Energy", up to the mood word if it's on that row.
    en = next((it for it in items if _word(it, ("energy", "hp"))), None)
    if en:
        x0 = en["x1"] + en["h"] * .3
        x1 = en["x1"] + en["w"] * 6
        if mood and abs(mood["yc"] - en["yc"]) < en["h"] * 2 and mood["x0"] > x0:
            x1 = mood["x0"] - mood["h"] * .4
        px["energy"] = refine_bar(img, box(x0, en["yc"] - en["h"] * .45, x1, en["yc"] + en["h"] * .45))
    else:
        notes.append("energy: no 'Energy' label found")

    # Stats. Words like "Speed" appear twice (the stat row and the training
    # buttons): the stat row is the one with numbers right under the words.
    # The 5 numbers on that row, left to right, are Speed..Wit.
    nums = [it for it in items if re.fullmatch(r"[A-Z]?\s*\d{2,4}", it["t"])]
    all_words = {w for ws in STAT_WORDS.values() for w in ws}
    below = []
    for it in items:
        if not _has_word(it, all_words):
            continue
        near = [n for n in nums if it["x0"] - it["h"] < n["xc"] < it["x1"] + it["h"]
                and 0 < n["yc"] - it["yc"] < it["h"] * 3.5]
        if near:
            below.append((it, min(near, key=lambda n: n["yc"] - it["yc"])))
    labels = {}
    if below:
        row_y = statistics.median(n["yc"] for _, n in below)
        label_y = statistics.median(l["yc"] for l, _ in below)
        row = sorted((n for n in nums if abs(n["yc"] - row_y) < n["h"] * .6), key=lambda n: n["xc"])
        skill = next((it for it in items if "skill" in it["t"].lower()
                      and abs(it["yc"] - label_y) < it["h"]), None)
        if skill and len(row) > 5:   # drop the Skill Pts number
            row.remove(min(row, key=lambda n: abs(n["xc"] - skill["xc"])))
        if len(row) >= 2:
            col = min(b["xc"] - a["xc"] for a, b in zip(row, row[1:]))
            hs = statistics.median(n["h"] for n in row)
            x_first = row[0]["xc"]
            for n in row:
                k = round((n["xc"] - x_first) / col)
                if 0 <= k < 5:
                    labels[scr.STATS[k]] = n
            for k, s in enumerate(scr.STATS):
                xc = labels[s]["xc"] if s in labels else x_first + k * col
                px[f"stat_{s}"] = box(xc - col * .42, row_y - hs * .8, xc + col * .42, row_y + hs * .8)
            labels = {s: ({"yc": label_y}, None) for s in scr.STATS}
    if not labels:
        notes.append("stats: couldn't find the Speed/Stamina/Power/Guts/Wit numbers")

    # Gains: the "+NN" texts. Each lines up with a stat column; one more is skill points.
    gains = [it for it in items if re.fullmatch(r"\+\s*\d{1,3}", it["t"].replace(" ", ""))]
    if labels and gains:
        xs = {s: (px[f"stat_{s}"][0] + px[f"stat_{s}"][2]) / 2 for s in scr.STATS if f"stat_{s}" in px}
        col = statistics.median(b - a for a, b in zip(sorted(xs.values()), sorted(xs.values())[1:]))
        in_col = [g for g in gains if min(abs(g["xc"] - x) for x in xs.values()) < col * .45
                  and abs(g["yc"] - statistics.median(l["yc"] for l, _ in labels.values())) < col * 2]
        if in_col:
            gy = statistics.median(g["yc"] for g in in_col)
            gh = statistics.median(g["h"] for g in in_col)
            for s, x in xs.items():
                px[f"gain_{s}"] = box(x - col * .45, gy - gh * .85, x + col * .45, gy + gh * .85)
            rest = [g for g in gains if g not in in_col]
            skill = next((it for it in items if "skill" in it["t"].lower()), None)
            if rest:
                g = min(rest, key=lambda g: abs(g["xc"] - skill["xc"]) + abs(g["yc"] - skill["yc"])) \
                    if skill else rest[0]
                px["gain_skill"] = box(g["xc"] - col * .45, g["yc"] - g["h"] * .85,
                                       g["xc"] + col * .45, g["yc"] + g["h"] * .85)
            elif skill:
                notes.append("gain_skill: no '+NN' next to Skill Pts (pick a training that gives skill points)")
        else:
            notes.append("gains: the '+NN' numbers don't line up with the stats")
    elif labels:
        notes.append("gains: no '+NN' found. Select (tap) a training first, then try again")

    # Failure: a band across the whole width, since the bubble moves with the button.
    fail = next((it for it in items if "fail" in it["t"].lower()), None)
    if fail:
        # Only as wide as the game's text, so desktop edges don't confuse the OCR.
        left = min(it["x0"] for it in items) - fail["h"]
        right = max(it["x1"] for it in items) + fail["h"]
        px["fail"] = box(left, fail["yc"] - fail["h"] * 1.1, right, fail["yc"] + fail["h"] * 1.1)
    else:
        notes.append("fail: no 'Failure NN%' text found")

    cards = find_card_slots(img)
    for i, c in enumerate(cards[:scr.CARD_SLOTS]):
        px[f"card{i + 1}"] = box(*c)
    if not cards:
        notes.append("cards: no bond bars found (support cards won't be read)")

    regions = {k: [round(v[0] / W, 5), round(v[1] / H, 5),
                   round((v[2] - v[0]) / W, 5), round((v[3] - v[1]) / H, 5)] for k, v in px.items()}
    return regions, notes


def refine_bar(img: Image.Image, b):
    """Trim the energy box to where the bar actually is (its non-background columns)."""
    x0, y0, x1, y1 = map(int, b)
    if x1 - x0 < 10 or y1 - y0 < 2:
        return b
    a = np.array(img.convert("RGB").crop((x0, y0, x1, y1))).astype(int)
    mid = a[a.shape[0] // 2]
    bg = np.median(np.concatenate([a[0], a[-1]]), axis=0)
    differs = np.abs(mid - bg).sum(axis=1) > 40
    if differs.sum() < (x1 - x0) * .2:
        return b
    idx = np.nonzero(differs)[0]
    return [x0 + int(idx[0]), y0, x0 + int(idx[-1]) + 1, y1]


def find_card_slots(img: Image.Image) -> list[list[float]]:
    """Support card slots, found from their bond bars: short, wide, colourful bars
    stacked in one column. Returns [x0, y0, x1, y1] boxes, top to bottom."""
    W, H = img.size
    k = max(1, W // 480)                      # work on a smaller copy for speed
    small = np.array(img.convert("RGB").resize((W // k, H // k)))
    hue, sat, val = scr._hsv(small)
    mask = ((sat > 0.35) & (val > 0.45)).reshape(small.shape[:2])
    comps = _components(mask)
    bars = []
    sw = small.shape[1]
    for x0, y0, x1, y1, n in comps:
        w, h = x1 - x0 + 1, y1 - y0 + 1
        if 0.04 * sw <= w <= 0.25 * sw and w >= 3.5 * h and n >= 0.7 * w * h:
            bars.append((x0, y0, x1, y1))
    # Keep the biggest group of bars with the same left edge and width.
    best = []
    for b in bars:
        group = [c for c in bars if abs(c[0] - b[0]) <= 2 + .03 * sw
                 and abs((c[2] - c[0]) - (b[2] - b[0])) <= .25 * (b[2] - b[0])]
        if len(group) > len(best):
            best = group
    if len(best) < 2:
        return []
    best.sort(key=lambda c: c[1])
    gap = min(b[1] - a[1] for a, b in zip(best, best[1:]))
    out = []
    for x0, y0, x1, y1 in best:
        # The slot is the portrait above the bar plus the bar (bar = bottom fifth).
        top = y1 - min(gap * .92, (x1 - x0) * 1.3)
        out.append([x0 * k, top * k, (x1 + 1) * k, (y1 + 1) * k + k])
    return out


def _components(mask: np.ndarray):
    """Connected blobs of True pixels: (x0, y0, x1, y1, pixel count)."""
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    out = []
    ys, xs = np.nonzero(mask)
    for sy, sx in zip(ys, xs):
        if seen[sy, sx]:
            continue
        stack = [(sy, sx)]
        seen[sy, sx] = True
        x0 = x1 = sx
        y0 = y1 = sy
        n = 0
        while stack:
            y, x = stack.pop()
            n += 1
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        out.append((x0, y0, x1, y1, n))
    return out


# --------------------------------------------------------------------------- #
# Whole setup
# --------------------------------------------------------------------------- #

def auto_setup(image: Image.Image | None = None, save: bool = True) -> tuple[dict | None, str]:
    """Find the game and its boxes. Returns (config or None, a report to show)."""
    candidates = []
    if image is not None:
        candidates.append(("the screenshot", [0, 0, image.width, image.height], image))
    else:
        win = find_game_window()
        if win:
            candidates.append(("the game window", win, None))
        for i, m in enumerate(monitors()):
            candidates.append((f"monitor {i + 1}", m, None))

    best = None
    for where, game_box, shot in candidates:
        shot = shot or scr.grab_screen(game_box)
        regions, notes = locate(shot)
        if best is None or len(regions) > len(best[1]):
            best = (where, regions, notes, game_box)
        if "date" in regions and len(regions) >= 10:
            break
    where, regions, notes, game_box = best
    if len(regions) < 5:
        return None, ("Couldn't find the training screen. Open Training in the game, "
                      "tap one training so its '+' numbers show, and try again.\n"
                      + "\n".join("  - " + n for n in notes))

    old = {}
    if os.path.exists(scr.CONFIG_FILE):
        with open(scr.CONFIG_FILE) as f:
            old = json.load(f)
    # Keep hand-drawn boxes this can't find (Grandmasters ones).
    keep = {k: v for k, v in old.get("regions", {}).items()
            if k.startswith("gm_") and old.get("game") == game_box}
    cfg = {"game": game_box, "regions": {**keep, **regions},
           "tuning": old.get("tuning", scr.DEFAULT_TUNING), "auto": True}
    if where == "the game window":
        cfg["window"] = "umamusume"
    report = [f"Found {len(regions)} boxes in {where}."]
    if notes:
        report.append("Not found:")
        report += ["  - " + n for n in notes]
    if save:
        scr.save_config(cfg)
    return cfg, "\n".join(report)


def main():
    img = Image.open(sys.argv[1]).convert("RGB") if len(sys.argv) > 1 else None
    if img is None:
        print("Reading the screen. Have the game on its Training screen with one training tapped.")
    cfg, report = auto_setup(img)
    print(report)
    if cfg:
        print("\nNow run:  python uma_screen.py debug" + (f" --image {sys.argv[1]}" if img else ""))


if __name__ == "__main__":
    main()
