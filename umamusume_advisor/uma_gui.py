#!/usr/bin/env python3
"""
T.W.E.R.K.A - window app
==============================

The same screen reader as uma_screen.py, in a window instead of the terminal.
Start it by double-clicking "Start T.W.E.R.K.A.bat" (Windows) or
"Start T.W.E.R.K.A.command" (Mac), or run:

    python uma_gui.py

Buttons:
  Find boxes     find the game's numbers by itself (game on Training, one training tapped)
  Draw boxes…    draw boxes by hand: only the ones it couldn't find, or all of them
  Check boxes    show what every box reads right now
  Start          read the game screen live and keep advising; it starts each
                 new turn by itself, so leave it running for the whole career

Tabs: Advice, This turn, Deck (your support cards and their events) and Event choice.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import uma_update


def startup_update() -> str:
    """Before loading anything else: fetch the newest version from GitHub and, if
    files changed, restart into it. Runs first so a newer version can always fix
    an older one. Returns a note for the status bar."""
    if "UMA_JUST_UPDATED" in os.environ:          # we're the restarted copy
        return os.environ["UMA_JUST_UPDATED"]
    try:
        with open(os.path.join(uma_update.HERE, ".uma_gui.json")) as f:
            if not json.load(f).get("auto_update", True):
                return ""
    except (OSError, ValueError):
        pass
    res = uma_update.update(timeout=4)
    if res["status"] == "updated" and res["changed"]:
        env = dict(os.environ, UMA_JUST_UPDATED=res["message"])
        subprocess.Popen([sys.executable, os.path.abspath(__file__)] + sys.argv[1:],
                         cwd=uma_update.HERE, env=env)
        sys.exit(0)
    return res["message"] if res["status"] == "failed" else ""


UPDATE_NOTE = startup_update() if __name__ == "__main__" else ""

try:
    import uma_screen as scr
except SystemExit as e:          # uma_screen exits with a message if packages are missing
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("T.W.E.R.K.A", str(e))
    sys.exit(1)

import uma_advisor as adv
import uma_autosetup as auto
import uma_chars
import uma_click
import uma_deck
import uma_textread as tr
from PIL import Image, ImageTk

SETTINGS_FILE = os.path.join(scr.HERE, ".uma_gui.json")
AUTO_DIST = "from trainee"
SCENARIOS = {"Normal (URA and others)": "ura", "Grandmasters": "gm"}
FRAG_FILL = {"red": "#e0323c", "blue": "#286ee6", "yellow": "#f5c81e"}
FLAGS = [("condition", "Bad status (Night Owl, Slacker...)"),
         ("race", "Optional race available"),
         ("goal", "Goal race this turn"),
         ("summer", "Summer camp next turn")]


def click_log(text: str) -> None:
    """What the click-through did, in uma_click.log (send it if clicking misbehaves)."""
    import time
    try:
        with open(os.path.join(scr.HERE, "uma_click.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + text + "\n")
    except OSError:
        pass


def turns_left(items, img=None):
    """The main screen's turn counters, which change every turn even when the date
    can't be read (Pre-Debut, the Grandmasters finals): the big "N turn(s) left"
    digit (read from its own crop; it's often missed in the whole-screen read) and
    the small "NN turn(s) Until ..." one. None if neither is found."""
    import re
    big = small = None
    for it in items:
        m = re.match(r"^(\d{1,2})\s*tur", it["t"].strip().lower())
        if m:
            small = int(m.group(1))
        if tr._letters(it["t"]) in ("left", "turnsleft", "turnleft"):
            near = [x for x in items if re.fullmatch(r"\d{1,2}", x["t"].strip())
                    and abs(x["yc"] - it["yc"]) < 2 * it["h"] and 0 < it["xc"] - x["xc"] < 4 * it["h"]]
            if near:
                big = int(near[0]["t"])
    if big is None and img is not None:
        word = next((it for it in items if tr._letters(it["t"]) in ("turns", "turn")
                     and any(tr._letters(x["t"]) == "left" and 0 < x["yc"] - it["yc"] < 2 * it["h"]
                             and abs(x["x0"] - it["x0"]) < it["h"] for x in items)), None)
        if word:
            h = word["h"]
            box = (int(word["x0"] - 2 * h), int(word["y0"] - .2 * h), int(word["x0"]),
                   int(word["y1"] + .9 * h))
            m = re.fullmatch(r"\d{1,2}", scr.ocr(img.crop(box)).strip())
            if m:
                big = int(m.group(0))
    return None if big is None and small is None else (big, small)


def outings_left(o: dict) -> int:
    return o["left"] if "left" in o else o["total"] - o["done"]


def merge_outings(old: list, new: list) -> list:
    """The Recreation window shows "3/4"; the partner window (after picking a group
    card) shows the outings left as arrows, which is more exact. Keep that count
    while the Recreation window still shows the same progress."""
    old_by = {o["name"]: o for o in old}
    if new and all(o.get("partner") for o in new):
        out = [dict(o) for o in old]
        for n in new:
            o = next((x for x in out if x["name"] == n["name"]), None)
            if o:
                o["left"] = n["left"]
            else:
                out.append({k: v for k, v in n.items() if k != "partner"})
        return out
    out = []
    for n in new:
        o = old_by.get(n["name"])
        if o and "left" in o and (o["done"], o["total"]) == (n["done"], n["total"]):
            out.append({**n, "left": o["left"]})
        else:
            out.append(dict(n))
    return out


def load_settings() -> dict:
    try:
        with open(SETTINGS_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


class App:
    @property
    def message(self) -> str:
        return ""

    @message.setter
    def message(self, text: str):
        """Status text from the reader thread: queued, so none is lost; poll() shows them."""
        if text:
            self.__dict__.setdefault("messages", []).append(text)

    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("T.W.E.R.K.A")
        root.minsize(480, 420)
        st = load_settings()
        self.sess = scr.Session("medium", st.get("scenario", "ura"))
        self.trainee = uma_chars.get(st.get("trainee")) if st.get("trainee") else None
        self.trainee_id = st.get("trainee")      # kept even before the list is downloaded
        self.dist_choice = st.get("distance_choice", AUTO_DIST if self.trainee_id
                                  else st.get("distance", "medium"))
        self.sess.distance = self.pick_distance()
        self.sess.gm["lv"].update(st.get("gm_lv", {}))
        self.sess.gm["target"] = st.get("gm_target", "auto")
        self.auto_update = tk.BooleanVar(value=st.get("auto_update", True))
        self.auto_start = tk.BooleanVar(value=st.get("auto_start", False))
        self.auto_click = tk.BooleanVar(value=st.get("auto_click", False))
        self.clicking = self.auto_click.get()   # plain copy the reader thread can read safely
        self.sess.deck = [d for d in st.get("deck", []) if isinstance(d, dict) and d.get("id")][:6]
        self.sess.sigs = st.get("sigs", {})
        self.sess.outings = st.get("outings", [])
        self.clicked_turn = None         # turn the trainings were last clicked through
        self.click_tries = 0             # attempts this turn (retried if the mouse was busy)
        self.click_now = False           # "Click through now" pressed
        self.click_wait_note = ""
        self.done_here = self.opened_here = None   # stats/energy/mood when last clicked/opened
        self.menu_checked = 0.0
        self.lv_read_held = None    # fragments held when the Insight Levels were last read
        self.tree_opened = False    # we opened the Insight Tree and must close it
        self.tree_tried = None
        self.save_pending = False
        self.outings_read = bool(st.get("outings"))
        self.outing_pending = None   # (turn, card) while the partner window was showing
        self.turns_left = None       # the "N turn(s) left" counter on the main screen
        self.turn_at_scan = None
        self.running = False         # Start pressed (the thread may still be finishing a read)
        self.opened_at = 0.0
        self.shown_unknown = None
        self.thumbs = []
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.dirty = threading.Event()   # set by the reader thread when advice changed
        self.message = ""                # status text from the reader thread
        self.build()
        self.refresh()
        if UPDATE_NOTE:
            self.set_status(UPDATE_NOTE)
        self.root.after(250, self.poll)
        # Fix the window's size once laid out, so new text scrolls or wraps instead of
        # making the window grow. You can still resize it yourself.
        self.show_trainee()
        if not uma_chars.have_file():
            def fetch():
                try:
                    uma_chars.download()
                    self.chars_done = "ok"
                except Exception as e:
                    self.message = f"Couldn't download the trainee list ({e.__class__.__name__})."
                    self.dirty.set()
            threading.Thread(target=fetch, daemon=True).start()
        root.update_idletasks()
        root.geometry(f"{max(600, root.winfo_reqwidth())}x{min(820, root.winfo_reqheight())}")
        if self.auto_start.get() and os.path.exists(scr.CONFIG_FILE):
            self.root.after(1000, self.toggle)
        root.protocol("WM_DELETE_WINDOW", self.quit)

    # ------------------------------------------------------------------ layout
    def build(self):
        pad = {"padx": 8, "pady": 4}
        who = ttk.Frame(self.root)
        who.pack(fill="x", padx=8, pady=(6, 0))
        ttk.Label(who, text="Trainee").pack(side="left")
        self.trainee_var = tk.StringVar(value=uma_chars.label(self.trainee) if self.trainee else "")
        self.trainee_box = ttk.Button(who, command=self.open_trainee_list, width=42)
        self.trainee_box.pack(side="left", padx=4)
        self.trainee_var.trace_add("write", lambda *a: self.trainee_box.config(
            text=(self.trainee_var.get() or "Choose your trainee…") + "  ▾"))
        self.trainee_var.set(self.trainee_var.get())
        self.trainee_info = ttk.Label(self.root, foreground="#555", justify="left")
        self.trainee_info.pack(fill="x", padx=8)
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        ttk.Label(top, text="Distance").pack(side="left")
        self.distance = tk.StringVar(value=self.dist_choice)
        d = ttk.Combobox(top, textvariable=self.distance, values=[AUTO_DIST] + adv.DISTANCES,
                         width=12, state="readonly")
        d.pack(side="left", padx=(4, 12))
        d.bind("<<ComboboxSelected>>", lambda e: self.changed_setting())
        ttk.Label(top, text="Scenario").pack(side="left")
        name = next(k for k, v in SCENARIOS.items() if v == self.sess.scenario)
        self.scenario = tk.StringVar(value=name)
        s = ttk.Combobox(top, textvariable=self.scenario, values=list(SCENARIOS),
                         width=22, state="readonly")
        s.pack(side="left", padx=4)
        s.bind("<<ComboboxSelected>>", lambda e: self.changed_setting())

        btns = ttk.Frame(self.root)
        btns.pack(fill="x", **pad)
        self.start_btn = ttk.Button(btns, text="▶ Start", command=self.toggle)
        self.start_btn.pack(side="left")
        ttk.Button(btns, text="Find boxes", command=self.find_boxes).pack(side="left", padx=4)
        ttk.Button(btns, text="Draw boxes…", command=self.setup).pack(side="left")
        ttk.Button(btns, text="Check boxes", command=self.check).pack(side="left", padx=4)
        ttk.Button(btns, text="Read a screenshot…", command=self.read_file).pack(side="left")
        ttk.Button(btns, text="New turn", command=self.new_turn).pack(side="right")

        opts = ttk.Frame(self.root)
        opts.pack(fill="x", padx=8)
        ttk.Checkbutton(opts, text="Start watching when it opens", variable=self.auto_start,
                        command=self.save_settings).pack(side="left")
        ttk.Checkbutton(opts, text="Click through the trainings for me", variable=self.auto_click,
                        command=self.click_changed).pack(side="left", padx=(12, 4))
        ttk.Button(opts, text="Click through now", command=self.click_through_now).pack(side="left")

        foot = ttk.Frame(self.root)
        foot.pack(side="bottom", fill="x", padx=8, pady=(0, 6))
        ttk.Checkbutton(foot, text="Update automatically when it opens", variable=self.auto_update,
                        command=self.save_settings).pack(side="left")
        ttk.Button(foot, text="Check for updates", command=self.check_updates).pack(side="right")
        ver = uma_update.installed_version()
        ttk.Label(foot, text=f"version {ver[:7]}" if ver else "", foreground="#888").pack(side="right", padx=6)

        # A small log you can scroll back through, instead of a line that grows.
        logf = ttk.Frame(self.root)
        logf.pack(fill="x", **pad)
        self.status = tk.Text(logf, height=3, wrap="word", font=("Segoe UI", 9),
                              foreground="#555", relief="flat", background=self.root.cget("bg"))
        sb = ttk.Scrollbar(logf, command=self.status.yview)
        self.status.config(yscrollcommand=sb.set, state="disabled")
        sb.pack(side="right", fill="y")
        self.status.pack(fill="x", expand=True)

        best = tk.Frame(self.root, bg="#1f7a4d")
        best.pack(fill="x", padx=8, pady=6)
        self.best = tk.Label(best, font=("Segoe UI", 20, "bold"), fg="white", bg="#1f7a4d",
                             anchor="w")
        self.best.pack(fill="x", padx=10, pady=(8, 0))
        self.why = tk.Label(best, font=("Segoe UI", 11), fg="#e6fff1", bg="#1f7a4d",
                            anchor="w", justify="left", wraplength=520)
        self.why.pack(fill="x", padx=10, pady=(0, 8))

        self.info = ttk.Label(self.root, font=("Segoe UI", 10))
        self.info.pack(fill="x", **pad)

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, **pad)
        advice = ttk.Frame(nb)
        nb.add(advice, text="Advice")
        self.table = ttk.Treeview(advice, columns=("score", "option", "notes"),
                                  show="headings", height=8)
        for col, w, txt in (("score", 60, "Score"), ("option", 150, "Option"),
                            ("notes", 320, "Why")):
            self.table.heading(col, text=txt)
            self.table.column(col, width=w, anchor="e" if col == "score" else "w")
        self.table.pack(fill="both", expand=True)
        self.tips = ttk.Label(advice, wraplength=520, justify="left")
        self.tips.pack(fill="x", pady=6)

        turn = ttk.Frame(nb)
        nb.add(turn, text="This turn")
        self.flag_vars = {}
        for key, text in FLAGS:
            v = tk.BooleanVar(value=self.sess.flags[key])
            ttk.Checkbutton(turn, text=text, variable=v,
                            command=lambda k=key, v=v: self.set_flag(k, v)).pack(anchor="w", pady=2)
            self.flag_vars[key] = v

        orow = ttk.Frame(turn)
        orow.pack(fill="x", pady=(6, 2))
        self.outing_label = ttk.Label(orow, text="")
        self.outing_label.pack(side="left")
        ttk.Button(orow, text="One fewer", command=lambda: self.fix_outings(-1)).pack(side="right")
        ttk.Button(orow, text="No outings left",
                   command=lambda: self.fix_outings(None)).pack(side="right", padx=4)

        self.gm_box = ttk.LabelFrame(turn, text="Grandmasters")
        row = ttk.Frame(self.gm_box)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="Fragments").pack(side="left")
        self.frags = tk.Canvas(row, width=8 * 26, height=24, highlightthickness=0)
        self.frags.pack(side="left", padx=6)
        self.next_label = ttk.Label(row)
        self.next_label.pack(side="left")
        row = ttk.Frame(self.gm_box)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="Held (fix by hand if misread)").pack(side="left")
        self.held = tk.IntVar(value=self.sess.gm["held"])
        self.spin(row, 8, self.held).pack(side="left", padx=6)
        row = ttk.Frame(self.gm_box)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="Insight Level:").pack(side="left")
        self.lv = {}
        for c in adv.GODDESS:
            ttk.Label(row, text=f" {c}").pack(side="left")
            v = tk.IntVar(value=self.sess.gm["lv"][c])
            self.spin(row, 5, v).pack(side="left")
            self.lv[c] = v
        row = ttk.Frame(self.gm_box)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="Aim for goddess").pack(side="left")
        aims = ["auto (lowest Insight)"] + [f"{c} – {g}" for c, g in adv.GODDESS.items()]
        cur = self.sess.gm["target"]
        self.aim = tk.StringVar(value=aims[0] if cur == "auto" else
                                next(a for a in aims if a.startswith(cur)))
        a = ttk.Combobox(row, textvariable=self.aim, values=aims, width=26, state="readonly")
        a.pack(side="left", padx=6)
        a.bind("<<ComboboxSelected>>", lambda e: self.gm_changed())

        self.build_deck(nb)

        ev = ttk.Frame(nb)
        nb.add(ev, text="Event choice")
        ttk.Label(ev, wraplength=520, justify="left",
                  text="Type each choice's effects, e.g. 'spd 10 energy -10 skill 15 mood 1'. "
                       "Words: speed stamina power guts wit skill energy mood bond hint."
                  ).pack(fill="x", pady=4)
        self.ev_entries = []
        for i in range(4):
            row = ttk.Frame(ev)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=f"Choice {i + 1}", width=9).pack(side="left")
            v = tk.StringVar()
            v.trace_add("write", lambda *a: self.score_event())
            ttk.Entry(row, textvariable=v).pack(side="left", fill="x", expand=True)
            self.ev_entries.append(v)
        self.ev_result = ttk.Label(ev, font=("Segoe UI", 12, "bold"))
        self.ev_result.pack(fill="x", pady=8)

    def build_deck(self, nb):
        deck = ttk.Frame(nb)
        nb.add(deck, text="Deck")
        self.deck_rows = ttk.Frame(deck)
        self.deck_rows.pack(fill="x", pady=(4, 2))
        row = ttk.Frame(deck)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="Add a card:").pack(side="left")
        self.card_q = tk.StringVar()
        self.card_q.trace_add("write", lambda *a: self.search_cards())
        ttk.Entry(row, textvariable=self.card_q, width=22).pack(side="left", padx=4)
        self.card_type = tk.StringVar(value="any type")
        t = ttk.Combobox(row, textvariable=self.card_type, state="readonly", width=9,
                         values=["any type"] + list(uma_deck.TYPE_NAME.values()))
        t.pack(side="left")
        t.bind("<<ComboboxSelected>>", lambda e: self.search_cards())
        self.japan = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Japan cards too", variable=self.japan,
                        command=self.search_cards).pack(side="left", padx=4)
        self.card_list = tk.Listbox(deck, height=4)
        self.card_list.pack(fill="x", pady=2)
        self.card_list.bind("<Double-Button-1>", lambda e: self.add_card())
        self.card_list.bind("<Return>", lambda e: self.add_card())
        row = ttk.Frame(deck)
        row.pack(fill="x")
        ttk.Button(row, text="Add to deck", command=self.add_card).pack(side="left")
        uma_deck.cards()
        self.card_note = ttk.Label(row, text=uma_deck.source_note, foreground="#888")
        self.card_note.pack(side="left", padx=6)
        if not uma_deck.have_file():
            self.get_cards_btn = ttk.Button(row, text="Download card list",
                                            command=self.download_cards)
            self.get_cards_btn.pack(side="left")
            self.root.after(1500, self.download_cards)
        self.link_box = ttk.LabelFrame(deck, text="Which card is this? (once per card; "
                                                   "it remembers the picture)")
        self.link_inner = ttk.Frame(self.link_box)
        self.link_inner.pack(fill="x")
        self.on_tr = ttk.Label(deck, justify="left", wraplength=520)
        self.on_tr.pack(fill="x", pady=4)

        evs = ttk.Frame(nb)
        nb.add(evs, text="Card events")
        self.card_ev = tk.Text(evs, height=14, wrap="word", font=("Segoe UI", 9))
        sb = ttk.Scrollbar(evs, command=self.card_ev.yview)
        self.card_ev.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.card_ev.pack(fill="both", expand=True)
        self.card_ev.tag_config("best", foreground="#1f7a4d", font=("Segoe UI", 9, "bold"))
        self.card_ev.tag_config("card", font=("Segoe UI", 10, "bold"))
        self.render_deck()
        self.search_cards()

    def download_cards(self):
        """Fetch the card list from GameTora in the background (first run only)."""
        if getattr(self, "downloading", False) or uma_deck.have_file():
            return
        self.downloading = True
        self.card_note.config(text="Downloading the card list from GameTora…")
        self.get_cards_btn.config(state="disabled")

        def work():
            try:
                note = uma_deck.download()
            except Exception as e:
                note = f"Couldn't download the card list ({e.__class__.__name__}). Try again later."
            self.cards_note = note      # picked up by poll() on the window's own thread
        threading.Thread(target=work, daemon=True).start()

    def cards_ready(self, note):
        self.downloading = False
        self.card_note.config(text=note)
        if uma_deck.have_file():
            self.get_cards_btn.pack_forget()
            self.deck_changed()
        else:
            self.get_cards_btn.config(state="normal")

    def render_deck(self):
        for w in self.deck_rows.winfo_children():
            w.destroy()
        if not self.sess.deck:
            ttk.Label(self.deck_rows, wraplength=520, justify="left",
                      text="No cards yet. Search below and add the 6 cards you picked for this "
                           "career (your friend's card too). Optional, but then it names the "
                           "cards, spots rainbow trainings and shows each card's events.").pack(fill="x")
        for i, d in enumerate(self.sess.deck):
            c = uma_deck.card(d["id"])
            if not c:
                continue
            row = ttk.Frame(self.deck_rows)
            row.pack(fill="x", pady=1)
            linked = len(self.sess.sigs.get(str(d["id"]), []))
            ttk.Label(row, text=uma_deck.label(c), width=40).pack(side="left")
            ttk.Label(row, text="LB").pack(side="left")
            v = tk.StringVar(value=str(d.get("lb", 4)))
            cb = ttk.Combobox(row, textvariable=v, values=["0", "1", "2", "3", "4"], width=2,
                              state="readonly")
            cb.pack(side="left", padx=2)
            cb.bind("<<ComboboxSelected>>", lambda e, i=i, v=v: self.set_lb(i, v.get()))
            ttk.Button(row, text="Remove", width=7,
                       command=lambda i=i: self.remove_card(i)).pack(side="left", padx=4)
            ttk.Label(row, text="✓ picture" if linked else "", foreground="#1f7a4d").pack(side="left")
            ttk.Label(self.deck_rows, text="      " + uma_deck.summary(c, d.get("lb", 4)),
                      foreground="#666").pack(fill="x")
        self.render_events()

    def search_cards(self):
        kind = self.card_type.get().lower()
        kind = "" if kind == "any type" else kind
        q = self.card_q.get()
        self.found = uma_deck.search(q, kind, not self.japan.get(),
                                     {d["id"] for d in self.sess.deck})[:40] if q or kind else []
        self.card_list.delete(0, "end")
        for c in self.found:
            self.card_list.insert("end", uma_deck.label(c) + (f"  {c['t']}" if c.get("t") else ""))

    def add_card(self):
        sel = self.card_list.curselection()
        if not sel and len(self.found) == 1:
            sel = (0,)
        if not sel:
            return
        if len(self.sess.deck) >= 6:
            messagebox.showinfo("Deck", "Your deck already has 6 cards. Remove one first.")
            return
        self.sess.deck.append({"id": self.found[sel[0]]["id"], "lb": 4})
        self.card_q.set("")
        self.deck_changed()

    def remove_card(self, i):
        del self.sess.deck[i]
        self.deck_changed()

    def set_lb(self, i, v):
        self.sess.deck[i]["lb"] = int(v)
        self.deck_changed()

    def deck_changed(self):
        self.sess.relink()
        self.save_settings()
        self.render_deck()
        self.search_cards()
        self.shown_unknown = None
        self.refresh()

    def link_picture(self, k, var):
        name = var.get()
        u = self.sess.unknown[k] if k < len(self.sess.unknown) else None
        if not u or not name:
            return
        if name == "Not in my deck":
            u["skip"] = True
        else:
            d = next(d for d in self.sess.deck if uma_deck.label(uma_deck.card(d["id"])) == name)
            uma_deck.link(self.sess.sigs, d["id"], u["sig"])
        self.sess.unknown = [x for x in self.sess.unknown if not x.get("skip")]
        self.deck_changed()

    def render_links(self):
        todo = [u for u in self.sess.unknown if not u.get("skip")] if self.sess.deck else []
        key = [id(u) for u in todo]
        if key == self.shown_unknown:
            return
        self.shown_unknown = key
        for w in self.link_inner.winfo_children():
            w.destroy()
        self.thumbs = []
        if not todo:
            self.link_box.pack_forget()
            return
        self.link_box.pack(fill="x", pady=4, before=self.on_tr)
        names = [uma_deck.label(uma_deck.card(d["id"])) for d in self.sess.deck
                 if uma_deck.card(d["id"])] + ["Not in my deck"]
        for i, u in enumerate(todo[:6]):
            cell = ttk.Frame(self.link_inner)
            cell.grid(row=i // 4, column=i % 4, padx=3, pady=3)
            if u.get("img") is not None:
                ph = ImageTk.PhotoImage(u["img"].resize((56, 56)))
                self.thumbs.append(ph)
                ttk.Label(cell, image=ph).pack()
            v = tk.StringVar()
            cb = ttk.Combobox(cell, textvariable=v, values=names, width=12, state="readonly")
            cb.pack()
            cb.bind("<<ComboboxSelected>>",
                    lambda e, k=self.sess.unknown.index(u), v=v: self.link_picture(k, v))

    def render_events(self):
        st = self.sess.state()
        key = (st.turn, st.energy, st.mood, sorted(st.stats.items()), json.dumps(self.sess.deck))
        if key == getattr(self, "events_key", None):
            return                       # unchanged: keep where you scrolled to
        self.events_key = key
        t = self.card_ev
        t.config(state="normal")
        t.delete("1.0", "end")
        if not self.sess.deck:
            t.insert("end", "Add your cards on the Deck tab to see their events here, "
                            "with the best choice for your energy, mood and stats right now.")
        for d in self.sess.deck:
            c = uma_deck.card(d["id"])
            if not c:
                continue
            t.insert("end", uma_deck.label(c) + "\n", "card")
            lines = uma_deck.events_text(c, lambda fx: adv.score_event_option(fx, st))
            for ln in lines or ["  No card events listed."]:
                t.insert("end", ln + "\n", "best" if "best now" in ln else ())
            t.insert("end", "\n")
        t.config(state="disabled")

    def spin(self, parent, top, var):
        """A number box that applies on the arrows, on Enter and when you click away."""
        sb = ttk.Spinbox(parent, from_=0, to=top, width=4, textvariable=var,
                         command=self.gm_changed)
        sb.bind("<Return>", lambda e: self.gm_changed())
        sb.bind("<FocusOut>", lambda e: self.gm_changed())
        return sb

    # ---------------------------------------------------------------- actions
    def save_settings(self):
        data = {"distance": self.sess.distance, "distance_choice": self.dist_choice,
                "trainee": self.trainee["id"] if self.trainee else self.trainee_id,
                "scenario": self.sess.scenario,
                "gm_lv": self.sess.gm["lv"], "gm_target": self.sess.gm["target"],
                "auto_update": self.auto_update.get(), "auto_start": self.auto_start.get(),
                "auto_click": self.auto_click.get(), "deck": self.sess.deck,
                "sigs": self.sess.sigs, "outings": self.sess.outings}
        try:
            with open(SETTINGS_FILE, "w") as f:
                json.dump(data, f)
        except OSError:
            pass

    def click_changed(self):
        if self.auto_click.get():
            if not uma_click.available():
                messagebox.showinfo("Click through the trainings",
                                    "This works on Windows only.")
                self.auto_click.set(False)
                return
            ok = messagebox.askokcancel(
                "Click through the trainings",
                "Each new turn, it will click each training once so it can read them all, "
                "then leave the best one selected. It never clicks the training that is "
                "already selected, so it won't start a training; you still click to train.\n\n"
                "It moves your mouse for a moment, so don't use the mouse while it says "
                "'Clicking…'.\n\nThe game's terms may not allow tools that click for you. "
                "Use it at your own risk. Turn it on?")
            if not ok:
                self.auto_click.set(False)
        self.clicking = self.auto_click.get()
        self.save_settings()
        if self.clicking and not self.running:
            self.toggle()                # clicking happens while watching: start it

    def click_through_now(self):
        """Click through the trainings once, now (asks the first time, like the tick box)."""
        if not self.clicking:
            self.auto_click.set(True)
            self.click_changed()
            if not self.clicking:
                return
        self.click_now = True
        if not self.running:
            self.toggle()
        self.set_status("Will click through the trainings as soon as the Training screen is read.")

    def pick_distance(self) -> str:
        """The chosen distance, or the trainee's best distance(s) on 'from trainee'."""
        if self.dist_choice != AUTO_DIST:
            return self.dist_choice
        return uma_chars.distance_key(self.trainee) if self.trainee else "medium"

    def open_trainee_list(self):
        """A list of every trainee; type to narrow it down, double-click or Enter to pick."""
        if not uma_chars.have_file():
            messagebox.showinfo("Trainee", "The trainee list is still downloading. "
                                           "Try again in a moment.")
            return
        w = tk.Toplevel(self.root)
        w.title("Choose your trainee")
        w.transient(self.root)
        w.geometry(f"+{self.trainee_box.winfo_rootx()}+{self.trainee_box.winfo_rooty() + 28}")
        q = tk.StringVar()
        row = ttk.Frame(w)
        row.pack(fill="x", padx=8, pady=(8, 4))
        ttk.Label(row, text="Search").pack(side="left")
        entry = ttk.Entry(row, textvariable=q, width=30)
        entry.pack(side="left", fill="x", expand=True, padx=4)
        japan = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Japan too", variable=japan,
                        command=lambda: fill()).pack(side="left")
        frame = ttk.Frame(w)
        frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        lb = tk.Listbox(frame, width=48, height=18, activestyle="dotbox")
        sb = ttk.Scrollbar(frame, command=lb.yview)
        lb.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        lb.pack(side="left", fill="both", expand=True)
        shown = []

        def fill():
            shown[:] = uma_chars.search(q.get(), not japan.get())
            lb.delete(0, "end")
            for c in shown:
                lb.insert("end", uma_chars.label(c))
            if shown:
                lb.selection_set(0)
                lb.activate(0)

        def pick(event=None):
            sel = lb.curselection()
            if not sel:
                return
            self.set_trainee(shown[sel[0]])
            w.destroy()

        def move(step):
            sel = lb.curselection()
            i = min(max((sel[0] if sel else -1) + step, 0), len(shown) - 1)
            lb.selection_clear(0, "end")
            lb.selection_set(i)
            lb.activate(i)
            lb.see(i)
            return "break"
        q.trace_add("write", lambda *a: fill())
        entry.bind("<Return>", pick)
        entry.bind("<Down>", lambda e: move(1))
        entry.bind("<Up>", lambda e: move(-1))
        lb.bind("<Double-Button-1>", pick)
        lb.bind("<Return>", pick)
        w.bind("<Escape>", lambda e: w.destroy())
        fill()
        if self.trainee in shown:
            i = shown.index(self.trainee)
            lb.selection_clear(0, "end")
            lb.selection_set(i)
            lb.see(i)
        entry.focus_set()

    def set_trainee(self, c):
        self.trainee, self.trainee_id = c, c["id"]
        self.trainee_var.set(uma_chars.label(c))
        if self.dist_choice != AUTO_DIST:
            self.dist_choice = AUTO_DIST
            self.distance.set(AUTO_DIST)
        self.changed_setting()

    def show_trainee(self):
        if self.trainee:
            best = " / ".join(d.capitalize() for d in uma_chars.best_distances(self.trainee))
            self.trainee_info.config(text=uma_chars.describe(self.trainee)
                                     + f"\nAiming stats for: {best}"
                                     + ("" if self.dist_choice == AUTO_DIST else
                                        f"  (but Distance is set to {self.dist_choice})"))
        elif not uma_chars.have_file():
            self.trainee_info.config(text="Downloading the trainee list from GameTora…")
        else:
            self.trainee_info.config(text="Pick your trainee and Distance follows its best "
                                          "distance aptitude.")

    def changed_setting(self):
        self.dist_choice = self.distance.get()
        self.show_trainee()
        with self.sess.lock:
            self.sess.distance = self.pick_distance()
            self.sess.scenario = SCENARIOS[self.scenario.get()]
        self.save_settings()
        self.refresh()

    def fix_outings(self, step):
        """Fix the card outings by hand: one fewer, or none left."""
        with self.sess.lock:
            for o in self.sess.outings:
                o["left"] = 0 if step is None else max(0, outings_left(o) + step)
        self.outings_read = True
        self.save_settings()
        self.refresh()

    def set_flag(self, key, var):
        with self.sess.lock:
            self.sess.flags[key] = var.get()
        self.refresh()

    def gm_changed(self):
        with self.sess.lock:
            gm = self.sess.gm
            for c, v in self.lv.items():
                try:
                    gm["lv"][c] = max(0, int(v.get()))
                except (tk.TclError, ValueError):
                    pass
            aim = self.aim.get().split()[0]
            gm["target"] = aim if aim in adv.GODDESS else "auto"
            try:
                held = min(8, max(0, int(self.held.get())))
            except (tk.TclError, ValueError):
                held = gm["held"]
            if held != gm["held"]:
                gm["held"] = held
                gm["slots"] = gm["slots"][:held]
        self.save_settings()
        self.refresh()

    def new_turn(self):
        with self.sess.lock:
            self.sess.trainings = {}
            self.sess.flags.update(goal=False, race=False)
        for k in ("goal", "race"):
            self.flag_vars[k].set(False)
        self.refresh()

    def config_or_warn(self) -> dict | None:
        if not os.path.exists(scr.CONFIG_FILE):
            messagebox.showinfo("T.W.E.R.K.A",
                                "Find the boxes first: open Training in the game, tap one "
                                "training, then press 'Find boxes'.")
            return None
        return scr.load_config()

    def missing_boxes(self, cfg) -> list[str]:
        """Boxes the advice needs that aren't set yet."""
        if cfg.get("layout"):
            return []          # read by its words: nothing to draw
        reg = cfg.get("regions", {})
        need = ["date", "mood", "energy", "fail", "gain_skill"] + \
            [f"{k}_{s}" for k in ("stat", "gain") for s in adv.STATS]
        if not any(k.startswith("card") for k in reg):
            need += ["card1", "card2", "card3"]
        if self.sess.scenario == "gm":
            need += [n for n, _ in scr.REGION_HELP if n.startswith("gm_")]
        return [n for n in need if n not in reg]

    def find_boxes(self, then_start=False):
        """Read every word on the training screen and place the boxes from them."""
        if self.running:
            self.toggle()
        self.set_status("Looking for the game… (keep it on the Training screen)")
        self.root.withdraw()            # don't cover the game while looking
        self.root.after(500, lambda: self._find_boxes(then_start))

    def _find_boxes(self, then_start):
        try:
            cfg, report = auto.auto_setup()
        except Exception as e:
            cfg, report = None, f"Finding the boxes failed: {e}"
        finally:
            self.root.deiconify()
        if not cfg:
            self.set_status(report)
            messagebox.showwarning("Find boxes", report)
            return
        missing = self.missing_boxes(cfg)
        self.set_status(report.splitlines()[0] + (" Missing: " + ", ".join(missing) if missing else
                                                  " All set."))
        if missing and messagebox.askyesno(
                "Find boxes", report + "\n\nDraw the missing boxes by hand now?\n"
                + ", ".join(missing)):
            self.draw_only(missing)
            return
        if then_start:
            self.toggle()

    def draw_only(self, names):
        cfg = scr.load_config()
        self.root.withdraw()
        self.root.after(400, lambda: self._draw_only(cfg, names))

    def _draw_only(self, cfg, names):
        try:
            shot = scr.grab_game(cfg)
        finally:
            self.root.deiconify()
        scr.calibrate(None, 0, master=self.root, on_done=self.setup_done, shot=shot, only=names)

    def toggle(self):
        if self.running:
            self.running = False
            self.stop.set()
            self.start_btn.config(text="▶ Start")
            self.set_status("Stopped.")
            return
        if not os.path.exists(scr.CONFIG_FILE):
            self.find_boxes(then_start=True)
            return
        cfg = scr.load_config()
        if cfg.get("auto") and not cfg.get("layout"):
            # Made by an older version's box finder: learn the screen the new way.
            self.find_boxes(then_start=True)
            return
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=5)      # an old reader still finishing a read
        self.stop.clear()
        self.thread = threading.Thread(target=self.watch, args=(cfg,), daemon=True)
        self.thread.start()
        self.running = True
        self.start_btn.config(text="■ Stop")
        self.set_status("Watching the game… open Training and tap each training once.")

    def watch(self, cfg):
        """Reader thread: same as `uma_screen.py watch`, without the terminal."""
        settler = scr.Settler()
        while not self.stop.is_set():
            try:
                reading = scr.read_screen(scr.grab_game(cfg), cfg)
            except Exception as e:      # keep the window alive; show the problem
                self.message = f"Reading failed: {e}"
                self.dirty.set()
                self.stop.wait(2)
                continue
            # Only trust a reading once frames agree (see Settler).
            try:
                self.handle(cfg, settler, reading)
            except Exception as e:      # log it and keep going, instead of stopping silently
                import traceback
                self.message = f"Something went wrong ({e.__class__.__name__}: {e}); still watching."
                self.dirty.set()
                click_log(traceback.format_exc())
                settler.reset()
                self.stop.wait(2)
            self.stop.wait(0.5)

    def handle(self, cfg, settler, reading):
        """Reader thread: one screen reading."""
        good = settler.add(reading)
        if not good:
            return
        before = self.sess.turn
        if self.sess.update(good):
            self.dirty.set()
        self.track_outing(before, good)
        if not good.get("training") and time.time() - self.menu_checked > 2.5:
            self.menu_checked = time.time()
            self.scan_screen(cfg)
            settler.reset()
        elif self.clicking and good.get("training"):
            self.maybe_click(cfg, good)
            settler.reset()          # the screen may have changed meanwhile

    def track_outing(self, before, reading):
        """Reader thread: count an outing as used. The partner window shows while you
        pick an outing; if the turn then ends without the Training screen showing
        in between, you went out, so one fewer is left."""
        pend = self.outing_pending
        if not pend:
            return
        if reading.get("training") and self.sess.turn == pend[0]:
            self.outing_pending = None          # picked something else (Training)
        elif self.sess.turn and before and self.sess.turn != before:
            self.outing_pending = None
            if before == pend[0]:
                with self.sess.lock:
                    for o in self.sess.outings:
                        if o["name"] == pend[1]:
                            o["left"] = max(0, outings_left(o) - 1)
                            self.wait_note(f"Used an outing with {o['name']}: "
                                           f"{o['left']} left.")
                self.save_pending = True

    def wait_note(self, text):
        """Reader thread: a status line, written once (not again while it's unchanged)."""
        if text != self.click_wait_note:
            self.click_wait_note = text
            self.message = text
            self.dirty.set()
            click_log(text)

    def here(self):
        """This turn, told apart by your stats, energy and mood (the date on the main
        screen scrolls and is often cut off)."""
        b = self.sess.base
        return (tuple(sorted(b["stats"].items())), b["energy"], b["mood"], self.sess.turn,
                self.turns_left)

    def need_tree(self) -> bool:
        """Grandmasters: read the Insight Levels if not read yet, or after absorbing
        Divine Wisdom (the fragments then start again from 0)."""
        return self.sess.scenario == "gm" and (
            self.lv_read_held is None or self.sess.gm["held"] < self.lv_read_held)

    def scan_screen(self, cfg):
        """Reader thread, on any screen but Training: read every word once, then
        read the Insight Tree if it's open; with clicking on, close the Tree if we
        opened it, or on the main screen open the Tree (when the levels are needed)
        or Training (once a turn)."""
        img = scr.grab_game(cfg)
        items = tr.read_all_text(img)
        left = turns_left(items, img)
        if left is not None:
            if self.turns_left is not None and left != self.turns_left and \
                    self.sess.turn == self.turn_at_scan:
                self.sess.reset_turn()      # the counter moved but the date didn't: a new turn
                self.dirty.set()
            self.turns_left = left
        self.turn_at_scan = self.sess.turn
        here = self.here()
        lv = tr.read_insight(img, items)
        if lv:
            with self.sess.lock:
                self.sess.gm["lv"].update(lv)
            self.lv_read_held = self.sess.gm["held"]
            self.save_pending = True
            self.wait_note("Read the Insight Levels: " + ", ".join(
                f"{adv.GODDESS[c]} {lv[c]}" for c in adv.GODDESS) + ".")
        outs = tr.read_outings(items, img)
        if outs is not None:
            with self.sess.lock:
                new = merge_outings(self.sess.outings, outs)
                changed = new != self.sess.outings
                self.sess.outings = new
            self.outings_read = True
            partner = [o for o in outs if o.get("partner")]
            self.outing_pending = (self.sess.turn, partner[0]["name"]) \
                if len(partner) == 1 else None
            if changed:
                self.save_pending = True
                self.wait_note("Card outings: " + (", ".join(
                    f"{o['name']} {outings_left(o)} left" for o in new) or "none available") + ".")
            return
        close = uma_click.tree_close_button(items)
        if close and self.clicking and self.tree_opened:
            if uma_click.mouse_still():
                self.wait_note("Closing the Insight Tree…")
                uma_click.click_in(cfg, img, close)
                self.tree_opened = False
                self.stop.wait(1.0)
            return
        if lv or not self.clicking:
            return
        btn = uma_click.menu_buttons(img, items)
        if not btn:
            if self.click_now or self.clicked_turn is None:
                self.wait_note("Auto-click is waiting for the main screen or the Training screen.")
            return
        if self.need_tree() and "tree" in btn and self.tree_tried != here:
            self.tree_tried = here
            if uma_click.mouse_still():
                self.wait_note("Opening the Tree to read the Insight Levels…")
                uma_click.click_in(cfg, img, btn["tree"])
                self.tree_opened = True
                self.stop.wait(1.5)
            return
        if "training" not in btn:
            return
        if here == self.done_here:
            self.wait_note("Auto-click: this turn's trainings are checked; waiting for the next turn.")
            return
        if here == self.opened_here and time.time() - self.opened_at < 20:
            return                      # just opened it; give the game a moment
        note = uma_click.open_training(cfg, img, self.stop, self.wait_note, items)
        if note.startswith("Opened"):
            # If the Training screen never shows (the click didn't land), try again later.
            self.opened_here, self.opened_at = here, time.time()
        self.wait_note(note)

    def maybe_click(self, cfg, reading):
        """Reader thread, on the Training screen: click through once per turn. A turn
        is its date plus your stats (so a misread date can't block it)."""
        here = self.here()
        turn = (self.sess.turn, tuple(sorted(self.sess.base["stats"].items())), self.turns_left)
        if turn != self.clicked_turn:
            self.clicked_turn, self.click_tries = turn, 0
        if self.click_tries >= 3 and not self.click_now:
            return
        self.click_now = False
        self.click_tries += 1
        self.click_wait_note = ""
        note = self.click_through(cfg)
        self.done_here = here
        if note.startswith(("Didn't click", "Stopped clicking: the training screen")):
            self.stop.wait(2)        # a passing reason (mouse in use, screen changing): retry
        else:
            self.click_tries = 3     # done for this turn

    def click_through(self, cfg) -> str:
        """Reader thread: select each training once this turn (see uma_click.py)."""

        def say(text):
            self.message = text
            self.dirty.set()

        def feed(r):
            if self.sess.update(r):
                self.dirty.set()

        def best():
            name = adv.recommend(self.sess.state())[0][0]
            return name.split()[-1].lower() if name.startswith("Train") else None

        try:
            note = uma_click.check_trainings(
                cfg, scr.grab_game, lambda g: scr.read_screen(g, cfg), feed, self.stop,
                lambda: {t for t in self.sess.trainings}, say, best)
        except Exception as e:
            note = f"Clicking failed: {e}"
        if note:
            say(note)
        click_log(note or "stopped")
        return note or ""

    def setup(self):
        if self.running:
            self.toggle()
        if os.path.exists(scr.CONFIG_FILE):
            cfg = scr.load_config()
            missing = self.missing_boxes(cfg)
            ans = messagebox.askyesnocancel(
                "Draw boxes",
                ("Draw only the missing boxes (" + ", ".join(missing) + ")?\n\n"
                 if missing else "Every box is set. Redraw just one?\n\n")
                + "Yes: " + ("draw just those." if missing else "pick which box.")
                + "\nNo: redraw every box from scratch.")
            if ans is None:
                return
            if ans:
                if not missing:
                    missing = self.pick_box()
                if missing:
                    self.draw_only(missing)
                return
        ans = messagebox.askyesnocancel(
            "Draw boxes",
            "Open the game's TRAINING screen first.\n\n"
            "Yes: take a screenshot of the screen in 5 seconds.\n"
            "No: pick a saved screenshot instead.")
        if ans is None:
            return
        if ans:
            self.root.withdraw()
            self.root.after(5000, self._setup_from_screen)
        else:
            path = filedialog.askopenfilename(
                title="Screenshot of the training screen",
                filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp"), ("All files", "*.*")])
            if path:
                scr.calibrate(None, 0, master=self.root, on_done=self.setup_done,
                              shot=Image.open(path))

    def pick_box(self) -> list[str]:
        """Ask which single box to redraw."""
        w = tk.Toplevel(self.root)
        w.title("Which box?")
        names = [n for n, _ in scr.REGION_HELP
                 if self.sess.scenario == "gm" or not n.startswith("gm_")]
        lb = tk.Listbox(w, height=min(20, len(names)), selectmode="extended")
        for n in names:
            lb.insert("end", n)
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        picked: list[str] = []

        def ok():
            picked.extend(names[i] for i in lb.curselection())
            w.destroy()
        ttk.Button(w, text="Draw these", command=ok).pack(pady=(0, 8))
        w.grab_set()
        self.root.wait_window(w)
        return picked

    def _setup_from_screen(self):
        try:
            shot = scr.grab_screen()
        finally:
            self.root.deiconify()
        scr.calibrate(None, 0, master=self.root, on_done=self.setup_done, shot=shot)

    def setup_done(self, saved):
        self.set_status("Boxes saved. Press Start." if saved else "Setup closed without saving.")

    def check(self):
        cfg = self.config_or_warn()
        if not cfg:
            return
        self.root.withdraw()
        self.root.after(400, lambda: self._check(cfg))

    def _check(self, cfg, game=None):
        try:
            game = game or scr.grab_game(cfg)
        finally:
            self.root.deiconify()
        self.set_status("Reading every box…")
        self.root.update_idletasks()
        self.show_text("What each box reads", scr.debug_report(game, cfg))
        self.set_status("Done. If a value is wrong, press 'Draw boxes…' and redraw just that box.")

    def read_file(self):
        cfg = self.config_or_warn()
        if not cfg:
            return
        path = filedialog.askopenfilename(
            title="Screenshot of a training", filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp"),
                                                         ("All files", "*.*")])
        if not path:
            return
        game = scr.load_game_image(path, cfg)
        self.set_status("Reading…")
        self.root.update_idletasks()
        self.sess.update(scr.read_screen(game, cfg))
        self.set_status(f"Read {os.path.basename(path)}.")
        self.refresh()

    def show_text(self, title, text):
        w = tk.Toplevel(self.root)
        w.title(title)
        t = tk.Text(w, width=80, height=34, font=("Consolas", 10))
        t.insert("1.0", text)
        t.config(state="disabled")
        t.pack(fill="both", expand=True)

    def score_event(self):
        st = self.sess.state()
        opts = [(i + 1, v.get().strip()) for i, v in enumerate(self.ev_entries) if v.get().strip()]
        if not opts:
            self.ev_result.config(text="")
            return
        scored = sorted(((adv.score_event_option(adv.parse_effects(t), st), n, t)
                         for n, t in opts), reverse=True)
        lines = [f"Pick choice {scored[0][1]}"] + [f"   {s:6.1f}  choice {n}: {t}"
                                                   for s, n, t in scored]
        self.ev_result.config(text="\n".join(lines))

    def check_updates(self):
        self.set_status("Checking GitHub for updates…")
        self.root.update_idletasks()
        info = uma_update.check(timeout=8)
        if info["status"] != "available":
            self.set_status(info["message"])
            return
        if not messagebox.askyesno("Update", info["message"] + "\n\nUpdate and restart now?"):
            self.set_status(info["message"])
            return
        self.stop.set()
        try:
            changed = uma_update.apply(info["sha"])
        except Exception as e:
            self.set_status(f"Update failed: {e}")
            return
        env = dict(os.environ, UMA_JUST_UPDATED=f"Updated to {info['sha'][:7]}: "
                   + (", ".join(changed) or "no file changes"))
        subprocess.Popen([sys.executable, os.path.abspath(__file__)], cwd=uma_update.HERE, env=env)
        self.quit()

    # ---------------------------------------------------------------- display
    def set_status(self, text):
        if not text or text == getattr(self, "last_status", None):
            return
        self.last_status = text
        self.status.config(state="normal")
        if self.status.index("end-1c") != "1.0":
            self.status.insert("end", "\n")
        self.status.insert("end", time.strftime("%H:%M  ") + text)
        if int(self.status.index("end-1c").split(".")[0]) > 300:     # keep the last 300 lines
            self.status.delete("1.0", "50.0")
        self.status.config(state="disabled")
        self.status.see("end")

    def poll(self):
        if self.save_pending:
            self.save_pending = False
            for c, v in self.lv.items():
                v.set(self.sess.gm["lv"][c])
            self.save_settings()
        if getattr(self, "chars_done", None):
            self.chars_done = None
            if self.trainee_id and not self.trainee:
                self.trainee = uma_chars.get(self.trainee_id)
                if self.trainee:
                    self.trainee_var.set(uma_chars.label(self.trainee))
            self.changed_setting()
        if getattr(self, "cards_note", None):
            note, self.cards_note = self.cards_note, None
            self.cards_ready(note)
        if self.dirty.is_set():
            self.dirty.clear()
            msgs, self.__dict__["messages"] = self.__dict__.get("messages", []), []
            for m in msgs:
                self.set_status(m)
            self.refresh()
        self.root.after(250, self.poll)

    def refresh(self):
        st = self.sess.state()
        results = adv.recommend(st)
        name, _, notes = results[0]
        self.best.config(text="Best: " + name)
        self.why.config(text="; ".join(notes) or " ")
        seen = [t.name.capitalize() for t in st.trainings]
        missing = [s.capitalize() for s in adv.STATS if s.capitalize() not in seen]
        stats = "  ".join(f"{s[:3].upper()} {st.stats[s]}" for s in adv.STATS)
        self.info.config(
            text=f"Turn {st.turn} ({adv.phase(st.turn).capitalize()})   energy {st.energy}   "
                 f"mood {st.mood}\n{stats}\nTrainings seen: {', '.join(seen) or 'none yet'}"
                 + (f"   (still to check: {', '.join(missing)})" if missing else ""))
        self.table.delete(*self.table.get_children())
        for n, score, nt in results:
            self.table.insert("", "end", values=(f"{score:.1f}", n, ", ".join(nt)))
        tips = adv.tips(st)
        self.outing_label.config(text="Card outings: " + (", ".join(
            f"{o['name']} {outings_left(o)} left" for o in st.outings) or "none read yet"
            + " (open Recreation in the game)"))
        outing_cards = [uma_deck.card(d["id"]) for d in self.sess.deck]
        if any(c and c["ty"] in ("friend", "group") for c in outing_cards) and not self.outings_read:
            tips.append("Your deck has a friend/group card: open Recreation in the game once "
                        "(then Cancel) so the app can read its outings and plan them.")
        for o in st.outings:
            if outings_left(o) > 0:
                tips.append(f"Outings with {o['name']}: {outings_left(o)} left. Best used "
                            "when you need energy or mood; don't leave any unused at the end.")
        if st.scenario == "gm" and self.lv_read_held is None:
            tips.append("Open the Tree in the game once so the app can read the goddesses' "
                        "Insight Levels (with clicking on, it opens it by itself).")
        self.tips.config(text="\n".join("• " + t for t in tips))
        for k, v in self.flag_vars.items():          # flags it set by itself (new turn, summer)
            if v.get() != self.sess.flags[k]:
                v.set(self.sess.flags[k])
        self.render_links()
        on = [f"{n.capitalize()}: {', '.join(c) or 'no cards'}"
              for n, c in self.sess.card_names.items()]
        self.on_tr.config(text=("Cards on each training this turn:\n" + "\n".join(on)) if on else "")
        self.render_events()

        if st.scenario == "gm":
            self.gm_box.pack(fill="x", pady=8)
            self.frags.delete("all")
            slots = st.gm["slots"]
            for i in range(8):
                c = slots[i] if i < len(slots) else ""
                x = 2 + i * 26
                self.frags.create_oval(x, 2, x + 20, 22, fill=FRAG_FILL.get(c, ""),
                                       outline="#999" if not c else FRAG_FILL[c], width=2)
            nxt = adv.gm_next(st)
            self.next_label.config(text=f"→ {adv.GODDESS[nxt]}" if nxt else "")
            if self.held.get() != st.gm["held"]:
                self.held.set(st.gm["held"])
        else:
            self.gm_box.pack_forget()

    def quit(self):
        self.stop.set()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=5)   # let a read in progress finish cleanly
        self.root.destroy()


def main():
    try:
        run()
    except Exception:
        # Started without a console (pythonw): show the error instead of vanishing.
        import traceback
        text = traceback.format_exc()
        try:
            with open(os.path.join(scr.HERE, "uma_error.log"), "w") as f:
                f.write(text)
        except OSError:
            pass
        try:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("T.W.E.R.K.A",
                                 "The advisor hit an error while opening. Press 'Check for "
                                 "updates' later, or send this to get it fixed (also saved "
                                 "in uma_error.log):\n\n" + text[-1500:])
        except Exception:
            pass
        uma_update.update(timeout=8)     # a fixed version may already be out
        sys.exit(1)


def run():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista" if sys.platform == "win32" else "clam")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
