"""
Tests for the advisor and the screen reader.

    python -m unittest test_uma.py -v

The screen-reading test draws a fake game screen with known numbers on it,
runs the real OCR over it and checks it reads them back. It is skipped if
the OCR package isn't installed.
"""

import os
import unittest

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


def fake_training_screen():
    """A desktop with a game window showing a training screen. The stat words
    also appear on the training buttons, like in the real game."""
    img = Image.new("RGB", (1600, 1000), (35, 40, 50))
    d = ImageDraw.Draw(img)
    gx, gy = 450, 30
    d.rectangle((gx, gy, gx + 700, gy + 950), fill=(248, 244, 236))
    f, fs, fb = _font(26), _font(22), _font(30)

    def put(x, y, t, c=(80, 60, 40), ft=f):
        d.text((gx + x, gy + y), t, font=ft, fill=c)

    put(20, 20, "Classic Year Late Apr")
    put(20, 80, "Energy", ft=fs)
    d.rectangle((gx + 120, gy + 82, gx + 500, gy + 104), fill=(205, 205, 205))
    d.rectangle((gx + 120, gy + 82, gx + 356, gy + 104), fill=(60, 150, 240))
    put(530, 78, "GOOD", (240, 120, 40), fb)
    names = ["Speed", "Stamina", "Power", "Guts", "Wit"]
    for i, (n, v) in enumerate(zip(names, ["523", "381", "410", "220", "305"])):
        x = 30 + i * 110
        if n in ("Speed", "Power"):
            put(x + 20, 560, "+14" if n == "Speed" else "+6", (240, 110, 20))
        put(x, 600, n, (90, 90, 90), fs)
        put(x + 10, 636, v)
        bx = 30 + i * 125
        d.ellipse((gx + bx, gy + 800, gx + bx + 105, gy + 905), fill=(120, 170, 230))
        put(bx + 12, 912, n, (60, 60, 60), _font(18))
    put(580, 600, "Skill Pts", (90, 90, 90), fs)
    put(600, 636, "245")
    put(600, 560, "+3", (240, 110, 20))
    put(40, 760, "Failure 8%", (40, 120, 220), fs)
    for i, (bar, hint) in enumerate([((245, 150, 30), True), ((70, 130, 240), False),
                                     ((60, 200, 90), False)]):
        x, y = 600, 140 + i * 120
        d.rectangle((gx + x, gy + y, gx + x + 80, gy + y + 85), fill=(185, 170, 200))
        d.rectangle((gx + x + 2, gy + y + 92, gx + x + 78, gy + y + 104), fill=bar)
        if hint:
            d.ellipse((gx + x, gy + y, gx + x + 20, gy + y + 20), fill=(230, 30, 30))
    return img


@unittest.skipUnless(HAVE_OCR, "rapidocr not installed")
class AutoSetupTests(unittest.TestCase):
    def test_finds_boxes_without_drawing(self):
        import uma_autosetup as auto
        img = fake_training_screen()
        regions, notes = auto.locate(img)
        self.assertEqual(notes, [])
        cfg = {"game": [0, 0, img.width, img.height], "regions": regions,
               "tuning": dict(scr.DEFAULT_TUNING)}
        r = scr.read_screen(img, cfg)
        self.assertEqual(r["turn"], 32)
        self.assertEqual(r["mood"], "good")
        self.assertAlmostEqual(r["energy"], 62, delta=3)
        self.assertEqual(r["stats"], {"speed": 523, "stamina": 381, "power": 410,
                                      "guts": 220, "wit": 305})
        self.assertEqual(r["gains"], {"speed": 14, "stamina": 0, "power": 6,
                                      "guts": 0, "wit": 0, "skill": 3})
        self.assertEqual(r["fail"], 8)
        self.assertEqual([(c["bonded"], c["hint"]) for c in r["cards"]],
                         [(True, True), (False, False), (False, False)])


if __name__ == "__main__":
    unittest.main()
