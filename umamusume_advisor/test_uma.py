"""
Tests for the advisor and the screen reader.

    python -m unittest test_uma.py -v

The screen-reading test draws a fake game screen with known numbers on it,
runs the real OCR over it and checks it reads them back. It is skipped if
the OCR package isn't installed.
"""

import os
import threading
import unittest
from unittest import mock

import uma_advisor as adv
import uma_screen as scr
from PIL import Image, ImageDraw, ImageFont


class ParsingTests(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(scr.parse_gain("+14"), 14)
        self.assertEqual(scr.parse_gain("14"), 0)          # no '+': not a gain
        self.assertEqual(scr.parse_gain("MAX"), 0)
        self.assertEqual(scr.parse_number("C 523"), 523)
        self.assertEqual(scr.parse_fail("Failure 12%"), 12)
        self.assertEqual(scr.parse_fail("Failure 129"), 12)  # '%' misread as 9

    def test_turn(self):
        self.assertEqual(scr.parse_turn("Junior Year Early Jan"), 1)
        self.assertEqual(scr.parse_turn("Classic Year Late Apr"), 32)
        self.assertEqual(scr.parse_turn("Senior Year Late Dec"), 72)
        self.assertIsNone(scr.parse_turn("hello"))

    def test_mood(self):
        self.assertEqual(scr.parse_mood("GREAT"), "great")
        self.assertEqual(scr.parse_mood("OOD"), "good")
        self.assertIsNone(scr.parse_mood(""))

    def test_infer_training(self):
        self.assertEqual(scr.infer_training({"speed": 14, "power": 6}), "speed")
        self.assertEqual(scr.infer_training({"stamina": 9, "guts": 4}), "stamina")
        self.assertEqual(scr.infer_training({"power": 11, "stamina": 5}), "power")
        self.assertEqual(scr.infer_training({"speed": 4, "power": 4, "guts": 9}), "guts")
        self.assertEqual(scr.infer_training({"wit": 10, "speed": 3}), "wit")
        self.assertIsNone(scr.infer_training({}))


class AdvisorTests(unittest.TestCase):
    def state(self, **kw):
        base = dict(turn=30, distance="medium", energy=70, mood="good",
                    stats={"speed": 500, "stamina": 350, "power": 400, "guts": 200, "wit": 300})
        base.update(kw)
        return adv.TurnState(**base)

    def test_goal_race_wins(self):
        s = self.state(goal_race_now=True)
        self.assertTrue(adv.recommend(s)[0][0].startswith("RACE"))

    def test_rest_when_exhausted(self):
        s = self.state(energy=15, trainings=[adv.Training("speed", {"speed": 12}, fail=35)])
        self.assertEqual(adv.recommend(s)[0][0], "Rest")

    def test_big_training_wins(self):
        s = self.state(trainings=[
            adv.Training("speed", {"speed": 25, "power": 10}, fail=2, rainbows=2),
            adv.Training("guts", {"guts": 8, "speed": 2, "power": 2}, fail=2),
        ])
        self.assertEqual(adv.recommend(s)[0][0], "Train Speed")

    def test_grandmasters_fragments(self):
        same = {"speed": 12, "power": 4}
        s = self.state(scenario="gm", trainings=[
            adv.Training("speed", dict(same), fail=2, frag="yellow"),
            adv.Training("power", dict(same), fail=2, frag="red", frag_x2=True),
        ])
        s.gm.update(held=3, slots=["red", "blue", "red"])
        # Equal gains: the doubled fragment wins.
        self.assertEqual(adv.recommend(s)[0][0], "Train Power")
        # 7 held: a double only gives 1, so it is worth the same as a single.
        s.gm.update(held=7, slots=["red"] * 7)
        self.assertEqual(adv.frag_value("red", 2, s), adv.frag_value("red", 1, s))
        # 8 held: no more fragments drop.
        s.gm.update(held=8, slots=["red"] * 8)
        self.assertEqual(adv.frag_value("red", 1, s), 0)
        self.assertIn("Darley Arabian", " ".join(adv.tips(s)))
        # Wisdom colour: 1st vs 5th fragment, by majority.
        s.gm["slots"] = ["red", "blue", "blue", "yellow", "blue", "blue", "red", "yellow"]
        self.assertEqual(adv.gm_next(s), "blue")
        # Fragments are ignored outside Grandmasters.
        s.scenario = "ura"
        self.assertNotIn("fragment", " ".join(n for r in adv.recommend(s) for n in r[2]))


def _font(size):
    for path in ("C:/Windows/Fonts/arialbd.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def fake_screen():
    """A 1280x800 'desktop' with a fake game drawn at (200, 40), 600x720."""
    img = Image.new("RGB", (1280, 800), (30, 30, 30))
    gx, gy = 200, 40
    d = ImageDraw.Draw(img)
    d.rectangle((gx, gy, gx + 600, gy + 720), fill=(250, 245, 235))
    f = _font(22)
    regions = {}

    def put(name, x, y, text, colour=(90, 60, 40), w=180, h=34):
        d.text((gx + x + 6, gy + y + 4), text, font=f, fill=colour,
               stroke_width=2, stroke_fill=(255, 255, 255))
        regions[name] = [x / 600, y / 720, w / 600, h / 720]

    put("date", 20, 10, "Classic Year Late Apr", w=300)
    put("mood", 420, 10, "GOOD", colour=(240, 120, 40), w=120)
    # Energy bar: 62% filled with colour, rest grey.
    d.rectangle((gx + 20, gy + 60, gx + 20 + 400, gy + 80), fill=(200, 200, 200))
    d.rectangle((gx + 20, gy + 60, gx + 20 + 248, gy + 80), fill=(60, 140, 240))
    regions["energy"] = [20 / 600, 60 / 720, 400 / 600, 20 / 720]

    stats = [523, 381, 410, 220, 305]
    gains = {"speed": "+14", "power": "+6"}
    for i, s in enumerate(adv.STATS):
        put(f"stat_{s}", 20 + i * 112, 600, str(stats[i]), w=100)
        put(f"gain_{s}", 20 + i * 112, 560, gains.get(s, ""), colour=(240, 110, 20), w=100)
    put("gain_skill", 20, 520, "+3", colour=(240, 110, 20), w=100)
    put("fail", 20, 650, "Failure 8%", colour=(40, 120, 220), w=300)

    # Card slots: 1 = orange bar with hint, 2 = blue bar, 3 = empty.
    for i, (bar, hint) in enumerate([((245, 150, 30), True), ((70, 130, 240), False)]):
        x, y = 500, 120 + i * 110
        d.rectangle((gx + x, gy + y, gx + x + 80, gy + y + 75), fill=(180, 160, 200))
        d.rectangle((gx + x, gy + y + 82, gx + x + 80, gy + y + 95), fill=bar)
        if hint:
            d.ellipse((gx + x, gy + y, gx + x + 18, gy + y + 18), fill=(230, 30, 30))
        regions[f"card{i + 1}"] = [x / 600, y / 720, 80 / 600, 96 / 720]
    regions["card3"] = [500 / 600, 340 / 720, 80 / 600, 96 / 720]

    # Grandmasters: fragment icons on the training buttons and the 8 slots.
    colours = {"red": (225, 50, 60), "blue": (40, 110, 230), "yellow": (245, 200, 30)}
    icons = [("red", True), ("blue", False), ("yellow", False), (None, False), ("red", False)]
    for i, (s, (c, x2)) in enumerate(zip(adv.STATS, icons)):
        x, y = 20 + i * 95, 430
        if c:
            d.ellipse((gx + x + 4, gy + y + 8, gx + x + 44, gy + y + 48), fill=colours[c])
        if x2:
            d.text((gx + x + 48, gy + y + 14), "x2", font=f, fill=(40, 40, 40))
        regions[f"gm_icon_{s}"] = [x / 600, y / 720, 85 / 600, 56 / 720]
    for i in range(8):
        x, y = 20 + i * 55, 120
        d.ellipse((gx + x, gy + y, gx + x + 40, gy + y + 40), outline=(200, 200, 200), width=3)
        if i < 3:
            d.ellipse((gx + x, gy + y, gx + x + 40, gy + y + 40),
                      fill=colours[["yellow", "red", "blue"][i]])
        regions[f"gm_frag{i + 1}"] = [x / 600, y / 720, 40 / 600, 40 / 720]

    cfg = {"game": [gx, gy, 600, 720], "regions": regions, "tuning": dict(scr.DEFAULT_TUNING)}
    return img, cfg


try:
    import rapidocr  # noqa: F401
    HAVE_OCR = True
except ImportError:
    HAVE_OCR = False


@unittest.skipUnless(HAVE_OCR, "rapidocr not installed")
class ScreenReadTests(unittest.TestCase):
    def test_reads_fake_screen(self):
        img, cfg = fake_screen()
        x, y, w, h = cfg["game"]
        r = scr.read_screen(img.crop((x, y, x + w, y + h)), cfg)
        self.assertEqual(r["turn"], 32)
        self.assertEqual(r["mood"], "good")
        self.assertAlmostEqual(r["energy"], 62, delta=2)
        self.assertEqual(r["stats"], {"speed": 523, "stamina": 381, "power": 410,
                                      "guts": 220, "wit": 305})
        self.assertEqual(r["gains"], {"speed": 14, "stamina": 0, "power": 6,
                                      "guts": 0, "wit": 0, "skill": 3})
        self.assertEqual(r["fail"], 8)
        self.assertEqual(r["training"], "speed")
        self.assertEqual(len(r["cards"]), 2)
        self.assertEqual([c["bonded"] for c in r["cards"]], [True, False])
        self.assertEqual([c["hint"] for c in r["cards"]], [True, False])
        icons = {s: (v["colour"], v["x2"]) for s, v in r["gm"]["icons"].items()}
        self.assertEqual(icons, {"speed": ("red", True), "stamina": ("blue", False),
                                 "power": ("yellow", False), "guts": ("", False),
                                 "wit": ("red", False)})
        self.assertEqual(r["gm"]["slots"], ["yellow", "red", "blue"] + [""] * 5)

        sess = scr.Session("medium", "gm")
        sess.update(r)
        st = sess.state()
        self.assertEqual(st.gm["held"], 3)
        self.assertEqual((st.trainings[0].frag, st.trainings[0].frag_x2), ("red", True))
        self.assertTrue(scr.gm_command(sess, "l blue 2"))
        self.assertTrue(scr.gm_command(sess, "a yellow"))
        self.assertEqual(sess.state().gm["lv"]["blue"], 2)
        self.assertEqual(adv.gm_target(sess.state()), "yellow")
        scr.render(sess, clear=False)


SCREENS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_screens")
# Real Global screenshots (Grandmasters, Junior Year Late Oct, same turn, each
# training tapped in turn) and what is really on them, checked by eye.
REAL = {
    "speed":   {"gains": {"speed": 30, "power": 9, "skill": 8}, "cards": [False, False], "preview": 1},
    "stamina": {"gains": {"stamina": 30, "guts": 14, "skill": 9}, "cards": [False, True], "preview": 2},
    "power":   {"gains": {"stamina": 11, "power": 12, "skill": 6}, "cards": [], "preview": 1},
    "guts":    {"gains": {"speed": 12, "power": 4, "guts": 12, "skill": 6}, "cards": [False], "preview": 1},
    "wit":     {"gains": {"speed": 13, "wit": 18, "skill": 11}, "cards": [True], "preview": 2},
}
GEMS = {"speed": "blue", "stamina": "yellow", "power": "red", "guts": "blue", "wit": "yellow"}


@unittest.skipUnless(HAVE_OCR, "rapidocr not installed")
class RealScreenTests(unittest.TestCase):
    """Find boxes on one real screenshot, then read all five with what it learned."""

    @classmethod
    def setUpClass(cls):
        import uma_textread as tr
        cls.tr = tr
        cls.layout, cls.notes = tr.learn_layout(Image.open(os.path.join(SCREENS, "gm_speed.png")))
        cls.reads = {n: tr.read_text(Image.open(os.path.join(SCREENS, f"gm_{n}.png")), cls.layout)
                     for n in REAL}

    def test_layout_found(self):
        self.assertIsNotNone(self.layout)
        for k in ("energy", "frags", "cards", "buttons"):
            self.assertIn(k, self.layout)

    def test_every_screen(self):
        for name, want in REAL.items():
            with self.subTest(training=name):
                r = self.reads[name]
                self.assertEqual(r["turn"], 20)                 # Junior Year Late Oct
                self.assertEqual(r["mood"], "great")
                self.assertEqual(r["stats"], {"speed": 258, "stamina": 302, "power": 196,
                                              "guts": 226, "wit": 271})
                self.assertEqual({k: v for k, v in r["gains"].items() if v}, want["gains"])
                self.assertEqual(r["fail"], 0)
                self.assertEqual(r["training"], name)
                self.assertEqual([c["bonded"] for c in r["cards"]], want["cards"])
                gm = r["gm"]
                self.assertEqual(gm["slots"], ["yellow", "yellow", "yellow", "red", "blue", "blue", "", ""])
                self.assertEqual(gm["preview"]["count"], want["preview"])
                for s, icon in gm["icons"].items():   # visible gems; the selected one may be hidden
                    if icon["colour"]:
                        self.assertEqual(icon["colour"], GEMS[s], s)

    def test_energy(self):
        self.assertAlmostEqual(self.reads["speed"]["energy"], 54, delta=6)

    def test_session_fills_in_fragments(self):
        sess = scr.Session("medium", "gm")
        for name in REAL:
            sess.update(self.reads[name])
        st = sess.state()
        self.assertEqual(st.gm["held"], 6)
        got = {t.name: (t.frag, t.frag_x2) for t in st.trainings}
        self.assertEqual(got, {"speed": ("blue", False), "stamina": ("yellow", True),
                               "power": ("red", False), "guts": ("blue", False),
                               "wit": ("yellow", True)})
        self.assertEqual({t.name: t.cards_building for t in st.trainings},
                         {"speed": 2, "stamina": 1, "power": 0, "guts": 1, "wit": 0})


class DeckTests(unittest.TestCase):
    """The deck names cards by their pictures, and spots rainbow trainings."""

    @classmethod
    def setUpClass(cls):
        import uma_textread as tr
        layout, _ = tr.learn_layout(Image.open(os.path.join(SCREENS, "gm_speed.png")))
        cls.reads = {n: tr.read_text(Image.open(os.path.join(SCREENS, f"gm_{n}.png")), layout)
                     for n in REAL}

    def test_card_data(self):
        import uma_deck
        self.assertGreater(len(uma_deck.cards()), 100)
        c = uma_deck.search("", "stamina")[0]
        self.assertEqual(c["ty"], "stamina")
        self.assertTrue(uma_deck.summary(c, 4).startswith("Lv"))
        lines = uma_deck.events_text(next(x for x in uma_deck.cards() if len(x["evs"]) > 1),
                                     lambda fx: fx.get("energy", 0))
        self.assertTrue(lines)

    def test_pictures_differ_between_cards(self):
        import uma_deck
        sigs = [c["sig"] for r in self.reads.values() for c in r["cards"]]
        for i, a in enumerate(sigs):
            for b in sigs[i + 1:]:
                self.assertGreater(uma_deck.distance(a, b), uma_deck.MATCH_DIST)

    def test_linked_card_gives_rainbow(self):
        import uma_deck
        sess = scr.Session("medium", "gm")
        stamina_card = uma_deck.search("", "stamina")[0]
        speed_card = uma_deck.search("", "speed")[0]
        sess.deck = [{"id": stamina_card["id"], "lb": 4}, {"id": speed_card["id"], "lb": 4}]
        for name in REAL:
            sess.update(self.reads[name])
        self.assertEqual(sess.trainings["stamina"].rainbows, 0)
        self.assertEqual(len(sess.unknown), 6)          # six different pictures, none linked
        # The orange card on Stamina is a stamina card: link it.
        orange = next(c for c in self.reads["stamina"]["cards"] if c["bonded"])
        uma_deck.link(sess.sigs, stamina_card["id"], orange["sig"])
        sess.relink()
        self.assertEqual(sess.trainings["stamina"].rainbows, 1)
        self.assertEqual(len(sess.unknown), 5)
        self.assertIn(stamina_card["n"] + " (orange)", sess.card_names["stamina"])


class ClickTests(unittest.TestCase):
    """Clicking through the trainings on a fake game made of the five screenshots."""

    def run_clicks(self, start="speed", seen=(), broken=()):
        import uma_click
        import uma_textread as tr
        layout, _ = tr.learn_layout(Image.open(os.path.join(SCREENS, "gm_speed.png")))
        img = {n: Image.open(os.path.join(SCREENS, f"gm_{n}.png")).convert("RGB") for n in REAL}
        cfg = {"game": [1000, 100, *img["speed"].size], "layout": layout}
        screen = {"now": start}
        clicks, fed = [], []

        def fake_click(x, y):
            gx, gy, gw, gh = cfg["game"]
            hit = min(layout["buttons"], key=lambda s: abs(layout["buttons"][s] - (x - gx) / gw))
            self.assertNotEqual(hit, screen["now"], "clicked the selected training (would train)")
            clicks.append(hit)
            if hit not in broken:
                screen["now"] = hit
        cache = {}

        def read(g):
            if g not in cache:
                cache[g] = tr.read_text(img[g], layout)
            return cache[g]
        with mock.patch.object(uma_click, "available", return_value=True), \
                mock.patch.object(uma_click, "click", fake_click), \
                mock.patch.object(uma_click, "mouse_still", return_value=True):
            note = uma_click.check_trainings(
                cfg, lambda c: screen["now"], read, lambda r: fed.append(r["training"]),
                threading.Event(), lambda: set(fed) | set(seen) | {start}, lambda t: None,
                lambda: "speed")
        return note, clicks, fed, screen["now"]

    def test_clicks_each_then_best(self):
        note, clicks, fed, now = self.run_clicks("speed")
        self.assertEqual(clicks, ["stamina", "power", "guts", "wit", "speed"])
        self.assertEqual(fed, ["stamina", "power", "guts", "wit", "speed"])
        self.assertEqual(now, "speed")
        self.assertIn("left Speed selected", note)

    def test_skips_seen_and_never_clicks_selected(self):
        note, clicks, fed, now = self.run_clicks("power", seen={"stamina"})
        self.assertEqual(clicks, ["speed", "guts", "wit", "speed"][:len(clicks)])
        self.assertNotIn("power", clicks)
        self.assertNotIn("stamina", clicks)

    def test_stops_if_click_does_nothing(self):
        note, clicks, fed, now = self.run_clicks("speed", broken={"stamina"})
        self.assertEqual(clicks, ["stamina", "stamina"])
        self.assertIn("didn't get selected", note)


class MainScreenTests(unittest.TestCase):
    """Finding the Training button on the career's main screen, summer camp too."""

    def test_main_screens(self):
        import uma_click
        for name in ("menu", "menu_summer"):
            with self.subTest(screen=name):
                pt = uma_click.find_main_menu(Image.open(os.path.join(SCREENS, f"{name}.png")))
                self.assertIsNotNone(pt)
                self.assertAlmostEqual(pt[0], 223, delta=8)     # the Training button
                self.assertAlmostEqual(pt[1], 475, delta=8)

    def test_tree_button(self):
        import uma_click
        b = uma_click.menu_buttons(Image.open(os.path.join(SCREENS, "menu_summer.png")))
        self.assertAlmostEqual(b["tree"][0], 222, delta=8)
        self.assertAlmostEqual(b["tree"][1], 541, delta=8)

    def test_insight_tree(self):
        import uma_click
        import uma_textread as tr
        img = Image.open(os.path.join(SCREENS, "insight_tree.png"))
        items = tr.read_all_text(img)
        self.assertEqual(tr.read_insight(img, items), {"red": 3, "blue": 2, "yellow": 0})
        close = uma_click.tree_close_button(items)
        self.assertLess(close[0], 200)                     # Close, not Absorb
        self.assertIsNone(tr.read_insight(Image.open(os.path.join(SCREENS, "menu.png"))))

    def test_recreation_outings(self):
        import uma_textread as tr
        items = tr.read_all_text(Image.open(os.path.join(SCREENS, "recreation.png")))
        self.assertEqual(tr.read_outings(items),
                         [{"name": "Progenitors and Guides", "done": 3, "total": 4}])
        st = adv.TurnState(turn=30, distance="medium", energy=45, mood="normal",
                           stats={s: 400 for s in adv.STATS},
                           outings=[{"name": "Progenitors and Guides", "done": 3, "total": 4}])
        self.assertTrue(adv.recommend(st)[0][0].startswith("Recreation: Progenitors"))

    def test_recreation_partner(self):
        import uma_textread as tr
        img = Image.open(os.path.join(SCREENS, "recreation_partner.png"))
        outs = tr.read_outings(tr.read_all_text(img), img)
        self.assertEqual([(o["name"], o["left"]) for o in outs], [("Progenitors and Guides", 2)])

    def test_turns_left(self):
        import uma_gui
        import uma_textread as tr
        items = tr.read_all_text(Image.open(os.path.join(SCREENS, "gm_finals_menu.png")))
        self.assertEqual(uma_gui.turns_left(items), 5)
        items = tr.read_all_text(Image.open(os.path.join(SCREENS, "menu.png")))
        self.assertIn(uma_gui.turns_left(items), (9, None))    # the big digit isn't always read

    def test_not_on_training_screen(self):
        import uma_click
        self.assertIsNone(uma_click.find_main_menu(Image.open(os.path.join(SCREENS, "gm_wit.png"))))

    def test_summer_flag(self):
        self.assertEqual([t for t in range(1, 73) if adv.summer_next(t)], [36, 60])


class SettleTests(unittest.TestCase):
    def test_flickering_gain(self):
        base = {"turn": 38, "stats": {"speed": 617}, "training": "wit", "fail": 0, "cards": []}
        st = scr.Settler()
        out = None
        for skill in (35, 40, 35):
            out = st.add({**base, "gains": {"wit": 22, "skill": skill}})
        self.assertEqual(out["gains"], {"wit": 22, "skill": 35})

    def test_different_screens_not_trusted(self):
        st = scr.Settler()
        st.add({"turn": 38, "stats": {}, "training": "wit", "fail": 0, "gains": {}, "cards": []})
        self.assertIsNone(st.add({"turn": 38, "stats": {}, "training": "guts", "fail": 0,
                                  "gains": {}, "cards": []}))


class OutingCountTests(unittest.TestCase):
    """An outing is counted as used when the turn ends after the partner window."""

    def fake(self, left=2):
        import types
        import uma_gui
        sess = scr.Session("medium", "gm")
        sess.outings = [{"name": "Progenitors and Guides", "done": 3, "total": 4, "left": left}]
        app = types.SimpleNamespace(sess=sess, outing_pending=None, save_pending=False,
                                    wait_note=lambda t: None)
        return app, lambda before, r: uma_gui.App.track_outing(app, before, r)

    def test_went_out(self):
        app, track = self.fake()
        app.sess.turn, app.outing_pending = 50, (50, "Progenitors and Guides")
        app.sess.turn = 51                    # the next turn began
        track(50, {"training": None})
        self.assertEqual(app.sess.outings[0]["left"], 1)
        self.assertIsNone(app.outing_pending)

    def test_cancelled_and_trained(self):
        app, track = self.fake()
        app.sess.turn, app.outing_pending = 50, (50, "Progenitors and Guides")
        track(50, {"training": "speed"})      # went to Training instead
        app.sess.turn = 51
        track(50, {"training": None})
        self.assertEqual(app.sess.outings[0]["left"], 2)


if __name__ == "__main__":
    unittest.main()
