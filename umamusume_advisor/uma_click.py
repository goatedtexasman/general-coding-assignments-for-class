"""
Click through the trainings for you (Windows only, off unless you turn it on).

On the career's main screen it first clicks Training (once a turn) to open it.

In the game, clicking a training that isn't selected only selects it (shows its
gains); clicking the selected one starts it. So this never clicks the training
that is already selected, and it checks the screen before and after every click:
  * before: the training screen must be showing (a Failure bubble is read), and
    the training to click must not be the selected one;
  * after: the clicked training must now be the selected one, or it stops.
It puts the mouse back where it was after each click, and waits while you're
moving the mouse yourself.

Note: the game's terms may not allow tools that click for you. It's off by
default; use it at your own risk.
"""

from __future__ import annotations

import sys
import time

STATS = ["speed", "stamina", "power", "guts", "wit"]


def available() -> bool:
    return sys.platform == "win32"


def _user32():
    import ctypes
    return ctypes.windll.user32


def cursor() -> tuple[int, int] | None:
    if not available():
        return None
    import ctypes
    from ctypes import wintypes
    pt = wintypes.POINT()
    _user32().GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def click(x: int, y: int) -> None:
    """Left click at a screen point, then put the mouse back."""
    u = _user32()
    back = cursor()
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    u.mouse_event(0x0002, 0, 0, 0, 0)     # left down
    time.sleep(0.05)
    u.mouse_event(0x0004, 0, 0, 0, 0)     # left up
    time.sleep(0.05)
    if back:
        u.SetCursorPos(*back)


def button_point(cfg: dict, stat: str) -> tuple[int, int] | None:
    """Screen point on a training button's name (its resting, not raised, spot)."""
    lay = cfg.get("layout") or {}
    if "buttons" not in lay or stat not in lay["buttons"] or not cfg.get("game"):
        return None
    gx, gy, gw, gh = cfg["game"]
    return (round(gx + lay["buttons"][stat] * gw),
            round(gy + (lay["button_y"] + .4 * lay["button_h"]) * gh))


MENU_WORDS = {"rest", "recreation", "skills", "races", "infirmary", "tree"}


def menu_buttons(img, items=None) -> dict:
    """On the career's main screen (Rest, Training, Skills, Infirmary, Recreation,
    Tree, Races; in summer camp "Rest & Recreation" is one button): where its
    Training and Tree buttons are in the image, e.g. {"training": (x, y)}.
    Empty anywhere else."""
    import uma_textread as tr
    if items is None:
        items = tr.read_all_text(img)
    words = {}
    for it in items:
        for w in it["t"].replace("&", " ").split():
            words.setdefault(tr._letters(w), it)
    if "failure" in words or "skills" not in words or len(MENU_WORDS & set(words)) < 3:
        return {}
    # Button labels are the word alone near the Skills row (not "training." in
    # what the trainee says).
    row = words["skills"]
    out = {}
    for name, rows in (("training", (-2, 2)), ("tree", (0, 6))):
        labels = [it for it in items if it["t"].strip().lower() == name
                  and rows[0] * row["h"] < it["yc"] - row["yc"] < rows[1] * row["h"]]
        if labels:
            out[name] = (labels[0]["xc"], labels[0]["yc"])
    return out


def find_main_menu(img, items=None) -> tuple[float, float] | None:
    """Where the main screen's Training button is, or None."""
    return menu_buttons(img, items).get("training")


def tree_close_button(items) -> tuple[float, float] | None:
    """On the Insight Tree window, its Close button (never Absorb)."""
    words = {it["t"].strip().lower(): it for it in items}
    if "insight tree" not in words or "absorb" not in words or "close" not in words:
        return None
    c = words["close"]
    return c["xc"], c["yc"]


def click_in(cfg, img, pt) -> None:
    """Click a point given in the screenshot's pixels."""
    gx, gy, gw, gh = cfg["game"]
    sx, sy = img.size
    click(gx + pt[0] * gw / sx, gy + pt[1] * gh / sy)


def open_training(cfg, img, stop, log=print, items=None) -> str:
    """Click the main screen's Training button. Returns a note ('' = not the main screen)."""
    pt = find_main_menu(img, items)
    if not pt:
        return ""
    if not mouse_still():
        return "Didn't open Training: the mouse is moving."
    log("Opening Training…")
    click_in(cfg, img, pt)
    stop.wait(1.0)
    return "Opened Training."


def mouse_still(seconds: float = 0.6) -> bool:
    a = cursor()
    time.sleep(seconds)
    return cursor() == a


def check_trainings(cfg, grab, read, feed, stop, seen, log=print, last=None) -> str:
    """Select each training not read yet this turn, one by one, and hand each
    settled reading to `feed`. `last` = a training to leave selected at the end
    (called with no arguments, after the others are read). Returns a note."""
    if not available():
        return "Clicking for you works on Windows only."
    if not (cfg.get("layout") or {}).get("buttons"):
        return "The training buttons weren't found; press Find boxes again."
    for _ in range(10):                       # wait while you're using the mouse
        if stop.is_set():
            return ""
        if mouse_still():
            break
    else:
        return "Didn't click: the mouse kept moving."

    def settle(target, tries=12):
        """Read until the frames agree (see uma_screen.Settler) with `target` selected."""
        import uma_screen
        settler = uma_screen.Settler()
        for _ in range(tries):
            if stop.wait(0.35):
                return None
            r = read(grab(cfg))
            if r.get("training") != target:
                settler.reset()
                continue
            good = settler.add(r)
            if good:
                return good
        return None

    def select(stat) -> str | None:
        """Click `stat` once (it must not be selected). None = done, else a problem."""
        r = read(grab(cfg))
        if not r.get("training"):
            return "Stopped clicking: the training screen isn't showing."
        if r["training"] == stat:
            return None
        pt = button_point(cfg, stat)
        if not pt:
            return f"Stopped clicking: no spot for {stat}."
        for attempt in range(2):          # the first click may only bring the game to the front
            log(f"Clicking {stat.capitalize()}…")
            click(*pt)
            got = settle(stat)
            if got:
                feed(got)
                return None
            r = read(grab(cfg))
            if r.get("training") and r["training"] != stat and attempt == 0:
                continue                  # still on the old one: try once more
            break
        return f"Stopped clicking: {stat.capitalize()} didn't get selected."

    for stat in STATS:
        if stop.is_set():
            return ""
        if stat in seen():
            continue
        problem = select(stat)
        if problem:
            return problem
    target = last() if last else None
    if target in STATS:
        problem = select(target)
        if problem:
            return problem
        return f"Checked every training; left {target.capitalize()} selected (click it once to train)."
    return "Checked every training."
