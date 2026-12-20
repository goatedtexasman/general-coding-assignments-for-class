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


if __name__ == "__main__":
    unittest.main()
