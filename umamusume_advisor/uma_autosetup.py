#!/usr/bin/env python3
"""
Find the game automatically
===========================

No boxes to draw: this finds the game window (Windows) or the monitor showing the
game, reads every word on its training screen once, and learns where the stats,
gains, Failure bubble, energy bar, support cards and (Grandmasters) fragments are.
See uma_textread.py for how a screen is then read.

    python uma_autosetup.py            # look at the screen now and save regions.json
    python uma_autosetup.py shot.png   # use a saved screenshot instead
"""

from __future__ import annotations

import json
import os
import sys

from PIL import Image

import uma_screen as scr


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
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():          # our own "Umamusume advisor" window
            return True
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
# Whole setup
# --------------------------------------------------------------------------- #

def auto_setup(image: Image.Image | None = None, save: bool = True) -> tuple[dict | None, str]:
    """Find the game and learn where everything is on its training screen.
    Returns (config or None, a report to show)."""
    import uma_textread as tr
    candidates = []
    if image is not None:
        candidates.append(("the screenshot", [0, 0, image.width, image.height], image))
    else:
        win = find_game_window()
        if win:
            candidates.append(("the game window", win, None))
        for i, m in enumerate(monitors()):
            candidates.append((f"monitor {i + 1}", m, None))

    found, last_notes = None, []
    for where, game_box, shot in candidates:
        shot = shot or scr.grab_screen(game_box)
        layout, notes = tr.learn_layout(shot)
        if layout:
            found = (where, game_box, layout, notes)
            break
        last_notes = notes
    if not found:
        return None, ("Couldn't find the training screen. Open Training in the game, "
                      "tap one training so its '+' numbers show, and try again.\n"
                      + "\n".join("  - " + n for n in last_notes))
    where, game_box, layout, notes = found
    old = {}
    if os.path.exists(scr.CONFIG_FILE):
        with open(scr.CONFIG_FILE) as f:
            old = json.load(f)
    cfg = {"game": game_box, "layout": layout, "regions": {},
           "tuning": old.get("tuning", scr.DEFAULT_TUNING), "auto": True}
    if where == "the game window":
        cfg["window"] = "umamusume"
    found_parts = ["stats", "gains", "failure", "selected training"]
    found_parts += [n for n, k in (("energy", "energy"), ("support cards", "cards"),
                                    ("Grandmasters fragments", "frags")) if k in layout]
    report = [f"Found the training screen in {where}: reading " + ", ".join(found_parts) + "."]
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
