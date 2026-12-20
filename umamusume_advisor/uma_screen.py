#!/usr/bin/env python3
"""
Umamusume screen reader
=======================

Reads the game straight off your screen and prints the best choice, using the
same scoring as uma_advisor.py. It only looks at the screen: it never clicks
or presses anything in the game.

Setup (once):
    pip install -r requirements.txt
    python uma_screen.py autosetup         # find the boxes by itself (game on Training)
    python uma_screen.py calibrate         # ...or draw the boxes by hand

Every career:
    python uma_screen.py watch --distance medium
    python uma_screen.py watch --distance medium --scenario gm   # Grandmasters

Then in the game, open Training and tap/hold each of the 5 trainings. The
advice updates as it sees each one. Type commands into the terminal while it
runs (type 'h' + Enter for the list).

Other commands:
    python uma_screen.py once  --image shot.png   # read one screenshot file
    python uma_screen.py debug [--image shot.png] # show what every box reads
"""

from __future__ import annotations

import argparse
import colorsys
import json
import os
import re
import sys
import threading
import time

try:
    import numpy as np
    from PIL import Image
except ImportError:
    sys.exit("Missing packages. Run:  pip install -r requirements.txt")

import uma_advisor as adv
import uma_deck

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(HERE, "regions.json")
DEBUG_DIR = os.path.join(HERE, "debug_crops")

STATS = adv.STATS
CARD_SLOTS = 6

# The boxes you draw during calibration, in order, with what to put each around.
REGION_HELP = [
    ("date", "the date text at the top, e.g. 'Classic Year Early Apr'"),
    ("mood", "the mood word (GREAT / GOOD / NORMAL / BAD / AWFUL)"),
    ("energy", "the whole energy bar, from its left end to its right end"),
] + [(f"stat_{s}", f"the current {s.upper()} number (just the digits)") for s in STATS] + [
    (f"gain_{s}", f"where the green/orange '+NN' for {s.upper()} appears on the training screen")
    for s in STATS
] + [
    ("gain_skill", "where the '+NN' skill points gain appears on the training screen"),
    ("fail", "the area above the training buttons where 'Failure NN%' appears "
             "(make it wide enough to cover any selected button)"),
] + [
    (f"card{i}", f"support card slot {i} on the training screen (portrait + bond bar). "
                 "Press S to skip slots you don't need")
    for i in range(1, CARD_SLOTS + 1)
] + [
    (f"gm_icon_{s}", f"GRANDMASTERS ONLY (press S if not): the fragment icon on the top left "
                     f"of the {s.upper()} training button, with its 'x2' mark if it has one")
    for s in STATS
] + [
    (f"gm_frag{i}", f"GRANDMASTERS ONLY (press S if not): fragment slot {i} of 8 "
                    "on the middle left of the screen")
    for i in range(1, 9)
]

# Colour thresholds used to read bars and icons. Saved in regions.json, so you
# can tune them there if `debug` shows they are wrong for your screen.
DEFAULT_TUNING = {
    "energy_min_saturation": 0.25,  # filled energy is colourful, empty is grey
    "bar_bottom_fraction": 0.22,    # bond bar = bottom part of a card slot box
    "card_present_fraction": 0.12,  # coloured bar pixels needed to count a card
    "hint_top_fraction": 0.35,      # "!" hint bubble = top part of the slot box
    "hint_red_fraction": 0.03,      # red pixels needed to count a hint
}


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

def load_config() -> dict:
    if not os.path.exists(CONFIG_FILE):
        sys.exit("No regions.json yet. Open Training in the game, tap a training, then run:\n"
                 "  python uma_screen.py autosetup      (or 'calibrate' to draw boxes by hand)")
    with open(CONFIG_FILE) as f:
        cfg = json.load(f)
    tuning = dict(DEFAULT_TUNING)
    tuning.update(cfg.get("tuning", {}))
    cfg["tuning"] = tuning
    return cfg


def save_config(cfg: dict) -> None:
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)
    print(f"Saved {CONFIG_FILE}")


# --------------------------------------------------------------------------- #
# Screen capture
# --------------------------------------------------------------------------- #

def grab_screen(box=None) -> Image.Image:
    """Screenshot of the given [x, y, w, h] box, or of the main monitor."""
    try:
        import mss
    except ImportError:
        sys.exit("Missing package 'mss'. Run:  pip install -r requirements.txt")
    with mss.mss() as sct:
        if box:
            x, y, w, h = box
            mon = {"left": x, "top": y, "width": w, "height": h}
        else:
            mon = sct.monitors[1]
        shot = sct.grab(mon)
        return Image.frombytes("RGB", shot.size, shot.rgb)


def crop(game: Image.Image, frac) -> Image.Image:
    """Crop a region given as fractions [fx, fy, fw, fh] of the game image."""
    W, H = game.size
    fx, fy, fw, fh = frac
    x0, y0 = int(fx * W), int(fy * H)
    x1, y1 = max(x0 + 1, int((fx + fw) * W)), max(y0 + 1, int((fy + fh) * H))
    return game.crop((x0, y0, x1, y1))


# --------------------------------------------------------------------------- #
# OCR
# --------------------------------------------------------------------------- #

_ENGINE = None


def ocr(img: Image.Image) -> str:
    """Read one line of text from a small crop."""
    global _ENGINE
    if _ENGINE is None:
        try:
            from rapidocr import RapidOCR
        except ImportError:
            sys.exit("Missing OCR package. Run:  pip install -r requirements.txt")
        _ENGINE = RapidOCR(params={"Global.log_level": "error"})
    # Small game text reads much better scaled up with a little padding.
    scale = max(1, round(64 / max(1, img.height)))
    img = img.convert("RGB").resize((img.width * scale, img.height * scale), Image.LANCZOS)
    pad = Image.new("RGB", (img.width + 16, img.height + 16), img.getpixel((0, 0)))
    pad.paste(img, (8, 8))
    res = _ENGINE(np.array(pad), use_det=False, use_cls=False, use_rec=True)
    txts = getattr(res, "txts", None) or ()
    return " ".join(t for t in txts if t).strip()


# --------------------------------------------------------------------------- #
# Turning OCR text and pixels into game values (pure functions, easy to test)
# --------------------------------------------------------------------------- #

def parse_number(text: str):
    """Largest number in the text, or None. '+14' -> 14, 'C 523' -> 523."""
    text = text.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1")
    nums = [int(n) for n in re.findall(r"\d+", text)]
    return max(nums) if nums else None


def parse_gain(text: str) -> int:
    # Training gains are always shown as '+NN'. Requiring the '+' stops other
    # numbers on non-training screens from being read as gains.
    if "MAX" in text.upper() or "+" not in text:
        return 0
    n = parse_number(text)
    return n if n is not None and n < 200 else 0


def parse_fail(text: str):
    m = re.search(r"(\d{1,3})\s*%", text)
    if m:
        return min(100, int(m.group(1)))
    n = parse_number(text)
    if n is None:
        return None
    # OCR sometimes reads '%' as a trailing 9: '129' for '12%'.
    if n > 100 and str(n).endswith("9"):
        n = int(str(n)[:-1])
    return min(100, n)


MONTHS = ["jan", "feb", "mar", "apr", "may", "jun",
          "jul", "aug", "sep", "oct", "nov", "dec"]


def parse_turn(text: str):
    """'Classic Year Late Apr' -> turn number (1-72), or None."""
    t = text.lower()
    if "junior" in t:
        year = 0
    elif "classic" in t:
        year = 1
    elif "senior" in t:
        year = 2
    elif "final" in t:
        return adv.TOTAL_TURNS
    else:
        return None
    # Look for the month after the year word, so "Junior" isn't read as "Jun".
    t = re.sub(r"junior|classic|senior|year", " ", t)
    month = next((i for i, m in enumerate(MONTHS) if re.search(r"\b" + m, t)), None)
    if month is None:
        return year * 24 + 1
    half = 1 if "late" in t else 0
    return year * 24 + month * 2 + half + 1


def parse_mood(text: str):
    t = text.lower()
    for mood in ("great", "good", "normal", "bad", "awful"):
        if mood in t:
            return mood
    # Partial reads: "OOD" -> good, "REA" -> great, "WFU" -> awful
    for frag, mood in (("rea", "great"), ("ood", "good"), ("orm", "normal"),
                       ("wfu", "awful"), ("ba", "bad")):
        if frag in t:
            return mood
    return None


# Which stats each training gives (used to tell which training is selected).
SIGNATURES = {
    "speed": {"speed", "power"},
    "stamina": {"stamina", "guts"},
    "power": {"power", "stamina"},
    "guts": {"speed", "power", "guts"},
    "wit": {"speed", "wit"},
}


def infer_training(gains: dict):
    """Work out which training is selected from the gains it shows."""
    nonzero = {s for s in STATS if gains.get(s, 0) > 0}
    if not nonzero:
        return None
    for name, sig in SIGNATURES.items():
        if nonzero == sig:
            return name
    return max(STATS, key=lambda s: gains.get(s, 0))


def _hsv(arr: np.ndarray):
    a = arr.reshape(-1, 3).astype(np.float32) / 255.0
    mx, mn = a.max(axis=1), a.min(axis=1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    r, g, b = a[:, 0], a[:, 1], a[:, 2]
    d = np.maximum(mx - mn, 1e-6)
    hue = np.where(mx == r, ((g - b) / d) % 6,
                   np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    return hue, sat, mx


def energy_percent(img: Image.Image, min_sat: float) -> int:
    """Filled part of the energy bar is colourful; the empty part is grey."""
    arr = np.array(img.convert("RGB"))
    h = arr.shape[0]
    band = arr[max(0, h // 2 - 2): h // 2 + 3]          # a few middle rows
    _, sat, val = _hsv(band)
    filled = ((sat > min_sat) & (val > 0.3)).reshape(band.shape[0], band.shape[1])
    cols = filled.mean(axis=0) > 0.5
    if not cols.any():
        return 0
    last = int(np.nonzero(cols)[0].max())
    return int(round(100 * (last + 1) / arr.shape[1]))


def read_card(img: Image.Image, tuning: dict) -> dict:
    """Is there a card in this slot, is its bond bar orange, does it have a hint?"""
    arr = np.array(img.convert("RGB"))
    h = arr.shape[0]
    bar = arr[int(h * (1 - tuning["bar_bottom_fraction"])):]
    hue, sat, val = _hsv(bar)
    colourful = (sat > 0.35) & (val > 0.45)
    present = colourful.mean() > tuning["card_present_fraction"]
    orange = colourful & (hue >= 15) & (hue <= 50)
    bonded = present and orange.sum() > 0.5 * colourful.sum()

    top = arr[: max(1, int(h * tuning["hint_top_fraction"]))]
    hue, sat, val = _hsv(top)
    red = (sat > 0.55) & (val > 0.55) & ((hue < 12) | (hue > 345))
    hint = present and red.mean() > tuning["hint_red_fraction"]
    return {"present": bool(present), "bonded": bool(bonded), "hint": bool(hint),
            "colour": round(float(colourful.mean()), 3), "red": round(float(red.mean()), 3)}


def trim_to_text(img: Image.Image) -> Image.Image:
    """Cut a wide strip down to its main cluster of non-background columns.
    The failure bubble moves with the selected button, so its box is a wide strip;
    OCR reads a short crop around the text far better than a long empty one."""
    arr = np.array(img.convert("RGB")).astype(int)
    h, w = arr.shape[:2]
    if w < 3 * h:
        return img
    bg = np.median(arr.reshape(-1, 3), axis=0)
    cols = (np.abs(arr - bg).sum(axis=2) > 90).any(axis=0)
    idx = np.nonzero(cols)[0]
    if idx.size == 0:
        return img
    # Group columns, allowing gaps (spaces between words) up to the strip height.
    groups, start, prev = [], idx[0], idx[0]
    for x in idx[1:]:
        if x - prev > h:
            groups.append((start, prev))
            start = x
        prev = x
    groups.append((start, prev))
    a, b = max(groups, key=lambda g: g[1] - g[0])
    return img.crop((max(0, a - h // 2), 0, min(w, b + h // 2 + 1), h))


def fragment_colour(img: Image.Image) -> str:
    """Grandmasters fragment colour in a crop: 'red', 'blue', 'yellow' or '' for none."""
    hue, sat, val = _hsv(np.array(img.convert("RGB")))
    ok = (sat > 0.45) & (val > 0.4)
    counts = {
        "red": int((ok & ((hue < 15) | (hue > 340))).sum()),
        "yellow": int((ok & (hue >= 40) & (hue <= 65)).sum()),
        "blue": int((ok & (hue >= 190) & (hue <= 250)).sum()),
    }
    best = max(counts, key=counts.get)
    return best if counts[best] / max(1, hue.size) >= 0.08 else ""


def drop_colour(img: Image.Image) -> Image.Image:
    """Paint the coloured fragment white so only the dark 'x2' text is left for OCR."""
    arr = np.array(img.convert("RGB"))
    _, sat, val = _hsv(arr)
    mask = ((sat > 0.3) & (val > 0.3)).reshape(arr.shape[:2])
    arr[mask] = 255
    return Image.fromarray(arr)


def read_gm(game: Image.Image, reg: dict, raw: dict | None) -> dict:
    """Fragment icon on each training button, and the 8 fragment slots."""
    icons = {}
    for s in STATS:
        name = f"gm_icon_{s}"
        if name not in reg:
            continue
        box = crop(game, reg[name])
        col = fragment_colour(box)
        x2 = bool(col) and "2" in ocr(drop_colour(box))
        icons[s] = {"colour": col, "x2": x2}
        if raw is not None:
            raw[name] = (col + (" x2" if x2 else "")) or "none"
    slots = []
    for i in range(1, 9):
        name = f"gm_frag{i}"
        if name in reg:
            slots.append(fragment_colour(crop(game, reg[name])))
    if raw is not None and slots:
        raw["gm_frags"] = " ".join(c or "-" for c in slots)
    return {"icons": icons, "slots": slots}


# --------------------------------------------------------------------------- #
# Reading a whole screen
# --------------------------------------------------------------------------- #

def read_screen(game: Image.Image, cfg: dict, raw: dict | None = None) -> dict:
    """Read every calibrated region. Missing regions are simply skipped.
    If Find boxes learned the screen's layout, read it by its words instead."""
    if cfg.get("layout"):
        import uma_textread
        return uma_textread.read_text(game, cfg["layout"], raw)
    reg = cfg["regions"]
    tun = cfg["tuning"]
    out: dict = {"stats": {}, "gains": {}, "cards": []}

    def text(name):
        if name not in reg:
            return ""
        t = ocr(crop(game, reg[name]))
        if raw is not None:
            raw[name] = t
        return t

    out["turn"] = parse_turn(text("date"))
    out["mood"] = parse_mood(text("mood"))
    if "energy" in reg:
        out["energy"] = energy_percent(crop(game, reg["energy"]), tun["energy_min_saturation"])
        if raw is not None:
            raw["energy"] = f"{out['energy']}%"
    for s in STATS:
        v = parse_number(text(f"stat_{s}"))
        if v is not None and v <= adv.STAT_CAP + 50:
            out["stats"][s] = v
        out["gains"][s] = parse_gain(text(f"gain_{s}"))
    out["gains"]["skill"] = parse_gain(text("gain_skill"))
    if "fail" in reg:
        t = ocr(trim_to_text(crop(game, reg["fail"])))
        if raw is not None:
            raw["fail"] = t
        out["fail"] = parse_fail(t)
    else:
        out["fail"] = None
    for i in range(1, CARD_SLOTS + 1):
        name = f"card{i}"
        if name in reg:
            info = read_card(crop(game, reg[name]), tun)
            if raw is not None:
                raw[name] = info
            if info["present"]:
                out["cards"].append(info)
    out["training"] = infer_training(out["gains"])
    if any(k.startswith("gm_") for k in reg):
        out["gm"] = read_gm(game, reg, raw)
    return out


# --------------------------------------------------------------------------- #
# Calibration window
# --------------------------------------------------------------------------- #

def calibrate(image_path: str | None, delay: int, master=None, on_done=None,
              shot: Image.Image | None = None, only: list[str] | None = None) -> None:
    """Draw the boxes. With `master` (the GUI), opens as a child window and calls
    on_done(saved) when closed instead of running its own main loop.
    With `only`, draws just those boxes on `shot` (a picture of the game area
    alone) and keeps every other box from regions.json."""
    try:
        import tkinter as tk
        from PIL import ImageTk
    except ImportError:
        sys.exit("Calibration needs tkinter (it comes with the python.org installer).")

    if shot is not None:
        shot = shot.convert("RGB")
    elif image_path:
        shot = Image.open(image_path).convert("RGB")
    else:
        print(f"Switch to the game's TRAINING screen. Screenshot in {delay} s...")
        time.sleep(delay)
        shot = grab_screen()

    old = {}
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            old = json.load(f)

    root = tk.Toplevel(master) if master is not None else tk.Tk()
    root.title("T.W.E.R.K.A - set up boxes")
    sw, sh = root.winfo_screenwidth() * 0.92, root.winfo_screenheight() * 0.85
    scale = min(1.0, sw / shot.width, sh / shot.height)
    view = shot.resize((int(shot.width * scale), int(shot.height * scale)))
    photo = ImageTk.PhotoImage(view)

    label = tk.Label(root, font=("Segoe UI", 12), justify="left", anchor="w")
    label.pack(fill="x")
    canvas = tk.Canvas(root, width=view.width, height=view.height, cursor="cross")
    canvas.pack()
    canvas.create_image(0, 0, image=photo, anchor="nw")

    steps = [("game", "the WHOLE game area (everything the game draws)")] + REGION_HELP
    state = {"i": 0, "start": None, "rect": None, "box": None}
    result = {"regions": {}}
    if only and old.get("game"):
        helps = dict(REGION_HELP)
        steps = [(n, helps.get(n, n)) for n in only]
        result = {"regions": dict(old.get("regions", {})), "game": old["game"],
                  "frame": [0, 0, shot.width, shot.height]}

    def show():
        name, desc = steps[state["i"]]
        label.config(text=f"Step {state['i'] + 1}/{len(steps)}: drag a box around {desc}\n"
                          "Enter = accept   S = skip   Esc = save and quit")

    def press(e):
        state["start"] = (e.x, e.y)
        if state["rect"]:
            canvas.delete(state["rect"])
        state["rect"] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=2)

    def drag(e):
        if state["start"]:
            x0, y0 = state["start"]
            canvas.coords(state["rect"], x0, y0, e.x, e.y)
            state["box"] = (min(x0, e.x), min(y0, e.y), abs(e.x - x0), abs(e.y - y0))

    def advance():
        if state["rect"]:
            canvas.itemconfig(state["rect"], outline="lime")
        state.update(start=None, rect=None, box=None)
        state["i"] += 1
        if state["i"] >= len(steps):
            finish()
        else:
            show()

    def accept(_e=None):
        if not state["box"] or state["box"][2] < 3 or state["box"][3] < 3:
            return
        x, y, w, h = (v / scale for v in state["box"])
        name = steps[state["i"]][0]
        if name == "game":
            result["game"] = [int(x), int(y), int(w), int(h)]
        else:
            gx, gy, gw, gh = result.get("frame", result.get("game"))
            result["regions"][name] = [round((x - gx) / gw, 5), round((y - gy) / gh, 5),
                                       round(w / gw, 5), round(h / gh, 5)]
        canvas.create_text(state["box"][0] + 2, state["box"][1] - 8, text=name,
                           anchor="w", fill="yellow", font=("Segoe UI", 9, "bold"))
        advance()

    def skip(_e=None):
        if steps[state["i"]][0] != "game":
            advance()

    def finish(_e=None):
        saved = "game" in result
        if saved:
            cfg = {"game": result["game"], "regions": result["regions"],
                   "tuning": old.get("tuning", DEFAULT_TUNING)}
            if "frame" in result:          # only some boxes redrawn: keep window tracking
                cfg.update({k: old[k] for k in ("window", "auto") if k in old})
            save_config(cfg)
        root.destroy()
        if on_done:
            on_done(saved)

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", drag)
    root.bind("<Return>", accept)
    root.bind("<KeyPress-s>", skip)
    root.bind("<Escape>", finish)
    root.protocol("WM_DELETE_WINDOW", finish)
    root.image_ref = photo          # keep the picture alive in a child window
    show()
    if master is None:
        root.mainloop()
    else:
        root.focus_force()


# --------------------------------------------------------------------------- #
# Advice from readings
# --------------------------------------------------------------------------- #

class Session:
    """Remembers what has been read this turn, plus your manual toggles."""

    def __init__(self, distance: str, scenario: str = "ura"):
        self.distance = distance
        self.scenario = scenario
        self.gm = adv.new_gm()
        self.turn = None
        self.base = {"energy": 100, "mood": "normal", "stats": {s: 100 for s in STATS}}
        self.trainings: dict = {}
        self.icons: dict = {}       # Grandmasters: gem colours seen on each button this turn
        self.flags = {"condition": False, "race": False, "goal": False, "summer": False}
        self.lock = threading.Lock()
        self.deck: list = []        # [{"id": card id, "lb": limit break}], up to 6
        self.sigs: dict = {}        # card id -> portrait signatures linked to it
        self.unknown: list = []     # card pictures not linked to a deck card yet
        self.card_reads: dict = {}  # training -> [(signature, bonded, hint)] this turn
        self.card_names: dict = {}  # training -> names of the deck cards on it
        self.outings: list = []     # card outings from the Recreation window

    def update(self, reading: dict) -> bool:
        """Merge a screen reading. Returns True if anything changed."""
        changed = False
        with self.lock:
            turn = reading.get("turn")
            if turn and self.turn and turn < self.turn - 6:
                self.outings = []          # an earlier date: a new career started
            if turn and turn != self.turn:
                self.turn, self.trainings, self.icons = turn, {}, {}
                self.card_reads, self.card_names = {}, {}
                self.flags.update(goal=False, race=False, summer=adv.summer_next(turn))
                changed = True
            for key in ("energy", "mood"):
                if reading.get(key) is not None and reading[key] != self.base[key]:
                    self.base[key] = reading[key]
                    changed = True
            for s, v in reading["stats"].items():
                if self.base["stats"].get(s) != v:
                    self.base["stats"][s] = v
                    changed = True
            gm = reading.get("gm") if self.scenario == "gm" else None
            if gm and gm["slots"]:
                # Fragments fill the slots in order; stop at the first empty one.
                held = []
                for c in gm["slots"]:
                    if not c:
                        break
                    held.append(c)
                if held != self.gm["slots"]:
                    self.gm.update(slots=held, held=len(held))
                    changed = True
            name = reading.get("training")
            if name:
                t = adv.Training(
                    name=name,
                    gains=reading["gains"],
                    fail=reading["fail"] if reading["fail"] is not None else 0,
                )
                self.card_reads[name] = [(c.get("sig"), c["bonded"], c["hint"])
                                         for c in reading["cards"]]
                self._note_unknown(reading["cards"])
                self._apply_cards(t)
                if gm:
                    t.frag, t.frag_x2 = self._fragment_for(name, gm)
                old = self.trainings.get(name)
                if old is None or self._sig(old) != self._sig(t):
                    self.trainings[name] = t
                    changed = True
        return changed

    def reset_turn(self) -> None:
        """A new turn the date didn't show (Pre-Debut, the finals): forget this
        turn's trainings."""
        with self.lock:
            self.trainings, self.icons, self.card_reads, self.card_names = {}, {}, {}, {}
            self.flags.update(goal=False, race=False)

    @staticmethod
    def _sig(t):
        return (t.gains, t.fail, t.cards_building, t.rainbows, t.bond_weight, t.hint, t.frag,
                t.frag_x2)

    def _apply_cards(self, t) -> None:
        """Cards on a training, named by the deck when their picture is linked.
        An orange card on a training of its own type gives a rainbow training."""
        build, rain, weight, names = 0, 0, 0.0, []
        reads = self.card_reads.get(t.name, [])
        for sig, bonded, hint in reads:
            d = uma_deck.match(sig, self.deck, self.sigs) if sig and self.deck else None
            c = uma_deck.card(d["id"]) if d else None
            names.append((c["n"] if c else "unknown card") + (" (orange)" if bonded else ""))
            if bonded and c and c["ty"] == t.name:
                rain += 1
            if not bonded:
                build += 1
                lv = uma_deck.level(c, d["lb"]) if c else 0
                weight += 1 + (uma_deck.effect(c, 1, lv) / 100 if c else 0)
        t.cards_building, t.rainbows = build, rain
        t.bond_weight = round(weight, 2) if any(n != "unknown card" for n in names) else 0.0
        t.hint = any(h for _, _, h in reads)
        self.card_names[t.name] = names

    def _note_unknown(self, cards) -> None:
        if not self.deck:
            return
        for c in cards:
            sig = c.get("sig")
            if not sig or uma_deck.match(sig, self.deck, self.sigs):
                continue
            if any(uma_deck.distance(sig, u["sig"]) < uma_deck.SAME_PICTURE for u in self.unknown):
                continue
            self.unknown.append({"sig": sig, "img": c.get("img")})
            del self.unknown[:-12]

    def relink(self) -> None:
        """Deck or linked pictures changed: name the cards again."""
        with self.lock:
            self.unknown = [u for u in self.unknown
                            if not uma_deck.match(u["sig"], self.deck, self.sigs)]
            for t in self.trainings.values():
                self._apply_cards(t)

    def _fragment_for(self, name: str, gm: dict) -> tuple[str, bool]:
        """Fragment colour and x2 for the selected training. Its own gem is often
        hidden under the Failure bubble, so use what the other screenshots this
        turn showed for that button; the faded preview in the fragment slots
        shows the colour too, and 2 previews = x2."""
        for s, icon in gm.get("icons", {}).items():
            if icon.get("colour"):
                seen = self.icons.setdefault(s, {})
                seen[icon["colour"]] = seen.get(icon["colour"], 0) + 1
        seen = self.icons.get(name, {})
        colour = max(seen, key=seen.get) if seen else ""
        preview = gm.get("preview") or {}
        if not colour:
            colour = preview.get("colour", "") or gm.get("icons", {}).get(name, {}).get("colour", "")
        x2 = gm.get("icons", {}).get(name, {}).get("x2", False)
        if preview.get("count"):
            x2 = preview["count"] >= 2
        return colour, x2

    def state(self) -> adv.TurnState:
        with self.lock:
            return adv.TurnState(
                turn=self.turn or 1, distance=self.distance,
                energy=self.base["energy"], mood=self.base["mood"],
                stats=dict(self.base["stats"]),
                condition=self.flags["condition"],
                race_available=self.flags["race"],
                goal_race_now=self.flags["goal"],
                summer_next=self.flags["summer"],
                trainings=list(self.trainings.values()),
                scenario=self.scenario,
                gm={**self.gm, "lv": dict(self.gm["lv"])},
                outings=[dict(o) for o in self.outings],
            )


def render(sess: Session, clear: bool = True) -> None:
    st = sess.state()
    if clear:
        os.system("cls" if os.name == "nt" else "clear")
    year = adv.phase(st.turn).capitalize()
    stats = "  ".join(f"{s[:3].upper()} {st.stats[s]}" for s in STATS)
    flags = [k for k, v in sess.flags.items() if v]
    print(f"Turn {st.turn} ({year})  |  {st.distance}  |  energy {st.energy}  |  mood {st.mood}")
    print(stats)
    if flags:
        print("Flags on: " + ", ".join(flags))
    if st.scenario == "gm":
        gm = st.gm
        frags = " ".join(c[0].upper() for c in gm["slots"]) or "none"
        lv = "  ".join(f"{c} {gm['lv'][c]}" for c in adv.GODDESS)
        print(f"Grandmasters: {gm['held']}/8 fragments [{frags}]  |  Insight {lv}"
              f"  |  aiming for {adv.GODDESS[adv.gm_target(st)]}")
    seen = [t.name.capitalize() for t in st.trainings]
    missing = [s.capitalize() for s in STATS if s.capitalize() not in seen]
    print(f"Trainings seen: {', '.join(seen) or 'none yet'}"
          + (f"   (still to check: {', '.join(missing)})" if missing else ""))
    results = adv.recommend(st)
    print("\n>>> BEST: " + results[0][0] + (f"   ({'; '.join(results[0][2])})" if results[0][2] else ""))
    for name, score, notes in results:
        extra = f"  - {', '.join(notes)}" if notes else ""
        print(f"  {score:7.1f}  {name}{extra}")
    for tip in adv.tips(st):
        print("  * " + tip)
    print("\nCommands: c=condition  r=race  g=goal race  s=summer next  "
          "d <dist>  n=new turn  q=quit")
    if st.scenario == "gm":
        print("Grandmasters: l <red|blue|yellow> <level>  a <colour|auto>  f <held>")


HELP = """Commands (type then Enter):
  c   toggle 'bad status condition'      r   toggle 'optional race available'
  g   toggle 'this is a goal race turn'  s   toggle 'summer camp next turn'
  d long / d mile / ...  change distance n   forget this turn's trainings
  q   quit
Grandmasters (watch --scenario gm):
  l red 2     set a goddess's Insight Level  a yellow / a auto  goddess to aim for
  f 5         set fragments held by hand (if the slots misread)"""


def command_loop(sess: Session, stop: threading.Event) -> None:
    keys = {"c": "condition", "r": "race", "g": "goal", "s": "summer"}
    while not stop.is_set():
        try:
            line = input().strip().lower()
        except (EOFError, KeyboardInterrupt):
            stop.set()
            return
        if not line:
            continue
        if line in ("q", "quit", "exit"):
            stop.set()
            return
        with sess.lock:
            if line[0] in keys:
                k = keys[line[0]]
                sess.flags[k] = not sess.flags[k]
            elif line.startswith("d ") and line[2:].strip() in adv.TARGETS:
                sess.distance = line[2:].strip()
            elif line == "n":
                sess.trainings = {}
            elif sess.scenario == "gm" and gm_command(sess, line):
                pass
            else:
                print(HELP)
                continue
        render(sess)


def gm_command(sess: Session, line: str) -> bool:
    """Grandmasters commands typed while watching. Call with sess.lock held."""
    parts = line.split()
    colours = {c[0]: c for c in adv.GODDESS}
    if parts[0] == "l" and len(parts) == 3 and parts[1][:1] in colours and parts[2].isdigit():
        sess.gm["lv"][colours[parts[1][0]]] = int(parts[2])
        return True
    if parts[0] == "a" and len(parts) == 2:
        if parts[1] == "auto":
            sess.gm["target"] = "auto"
            return True
        if parts[1][:1] in colours:
            sess.gm["target"] = colours[parts[1][0]]
            return True
    if parts[0] == "f" and len(parts) == 2 and parts[1].isdigit():
        held = min(8, int(parts[1]))
        sess.gm["held"] = held
        sess.gm["slots"] = sess.gm["slots"][:held]
        return True
    return False


def reading_key(reading: dict) -> str:
    """The reading as text, to see whether two frames agree (card pictures left out)."""
    cards = [{k: v for k, v in c.items() if k not in ("img", "sig")} for c in reading.get("cards", [])]
    return json.dumps({**reading, "cards": cards}, sort_keys=True)


class Settler:
    """Decides when a reading can be trusted. Normally two frames in a row must
    agree. Some screens animate (summer camp's sparkling bonus bubbles, a rainbow
    ring), so a number can flicker between frames: then if the last 3 frames agree
    on the screen (date, stats, selected training, failure), each gain is taken as
    the middle of the 3 values."""

    def __init__(self):
        self.recent: list = []

    @staticmethod
    def _core(r):
        return json.dumps([r.get("turn"), r.get("stats"), r.get("training"), r.get("fail")],
                          sort_keys=True)

    def add(self, reading: dict) -> dict | None:
        self.recent = (self.recent + [reading])[-3:]
        if len(self.recent) >= 2 and reading_key(self.recent[-2]) == reading_key(reading):
            return reading
        if len(self.recent) == 3 and len({self._core(r) for r in self.recent}) == 1:
            out = dict(reading)
            out["gains"] = {k: sorted(r["gains"].get(k, 0) for r in self.recent)[1]
                            for k in reading["gains"]}
            return out
        return None

    def reset(self):
        self.recent = []


def watch(distance: str, interval: float, scenario: str = "ura") -> None:
    cfg = load_config()
    sess = Session(distance, scenario)
    stop = threading.Event()
    threading.Thread(target=command_loop, args=(sess, stop), daemon=True).start()
    print("Watching the game window... open the Training screen and select each training.")
    render(sess, clear=False)
    settler = Settler()
    try:
        while not stop.is_set():
            reading = read_screen(grab_game(cfg), cfg)
            # Only trust a reading once two frames in a row agree, so frames
            # caught mid-animation are ignored.
            good = settler.add(reading)
            if good and sess.update(good):
                render(sess)
            stop.wait(interval)
    except KeyboardInterrupt:
        pass
    print("Bye!")


def once(image_path: str | None, distance: str, scenario: str = "ura") -> None:
    cfg = load_config()
    game = load_game_image(image_path, cfg)
    sess = Session(distance, scenario)
    sess.update(read_screen(game, cfg))
    render(sess, clear=False)


def load_game_image(image_path: str | None, cfg: dict) -> Image.Image:
    if image_path:
        x, y, w, h = cfg["game"]
        return Image.open(image_path).convert("RGB").crop((x, y, x + w, y + h))
    return grab_game(cfg)


def grab_game(cfg: dict) -> Image.Image:
    """Screenshot of the game. If it was found by its window, follow the window
    wherever it has moved to (boxes are fractions, so resizing is fine too)."""
    if cfg.get("window"):
        import uma_autosetup
        box = uma_autosetup.find_game_window(cfg["window"])
        if box:
            cfg["game"] = box
    return grab_screen(cfg["game"])


def debug(image_path: str | None) -> None:
    """Print what each box reads and save the crops so you can check them."""
    cfg = load_config()
    print(debug_report(load_game_image(image_path, cfg), cfg))


def debug_report(game: Image.Image, cfg: dict) -> str:
    """What each box reads, as text. Also saves every crop to debug_crops/."""
    os.makedirs(DEBUG_DIR, exist_ok=True)
    game.save(os.path.join(DEBUG_DIR, "_game.png"))
    for name, frac in cfg["regions"].items():
        crop(game, frac).save(os.path.join(DEBUG_DIR, f"{name}.png"))
    raw: dict = {}
    reading = read_screen(game, cfg, raw)
    lines = ["Text it found:" if cfg.get("layout") else "Raw reads per box:"]
    for name, val in raw.items():
        lines.append(f"  {name:12s} {val!r}")
    lines.append("\nUnderstood as:")
    for k in ("turn", "mood", "energy", "stats", "gains", "fail", "training"):
        lines.append(f"  {k:9s} {reading.get(k)}")
    if cfg.get("layout") and "gm" in reading:
        p = reading["gm"].get("preview", {})
        lines.append(f"  preview   {p.get('count', 0)} faded slot(s) {p.get('colour', '')}"
                     " (what the selected training adds; 2 = x2)")
    lines.append(f"  cards     {len(reading['cards'])} present, "
                 f"{sum(not c['bonded'] for c in reading['cards'])} not orange yet, "
                 f"hint={any(c['hint'] for c in reading['cards'])}")
    if "gm" in reading:
        icons = reading["gm"]["icons"]
        lines.append("  gm icons " + ", ".join(
            f"{s}={v['colour'] or '-'}{' x2' if v['x2'] else ''}" for s, v in icons.items()))
        lines.append("  gm frags " + " ".join(c or "-" for c in reading["gm"]["slots"]))
    lines.append(f"\nCrops saved in {DEBUG_DIR}")
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description="Read Umamusume off the screen and suggest the best choice.")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("calibrate", help="draw boxes over the game's numbers (run once)")
    c.add_argument("--image", help="calibrate on a saved screenshot instead of the live screen")
    c.add_argument("--delay", type=int, default=5, help="seconds before the screenshot")
    w = sub.add_parser("watch", help="read the screen live and keep advising")
    w.add_argument("--distance", default="medium", choices=list(adv.TARGETS))
    w.add_argument("--interval", type=float, default=0.5, help="seconds between reads")
    w.add_argument("--scenario", default="ura", choices=["ura", "gm"],
                   help="gm = Grandmasters (reads fragments too)")
    o = sub.add_parser("once", help="read one screen or screenshot and advise")
    o.add_argument("--image")
    o.add_argument("--distance", default="medium", choices=list(adv.TARGETS))
    o.add_argument("--scenario", default="ura", choices=["ura", "gm"])
    sub.add_parser("autosetup", help="find the boxes automatically (no drawing)").add_argument(
        "--image", help="use a saved screenshot instead of the live screen")
    d = sub.add_parser("debug", help="show what each box reads")
    d.add_argument("--image")
    a = p.parse_args()

    if a.cmd == "autosetup":
        import uma_autosetup
        img = Image.open(a.image).convert("RGB") if a.image else None
        print(uma_autosetup.auto_setup(img)[1])
    elif a.cmd == "calibrate":
        calibrate(a.image, a.delay)
    elif a.cmd == "watch":
        watch(a.distance, a.interval, a.scenario)
    elif a.cmd == "once":
        once(a.image, a.distance, a.scenario)
    else:
        debug(a.image)


if __name__ == "__main__":
    main()
