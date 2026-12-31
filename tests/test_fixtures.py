"""The snapshot fixtures agree with each other (kit 0.8.3): a swap that missed
a file shows here, not as a strange app test failure."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from sbae9kit import testing  # noqa: E402
from sbae9kit.testing import fixture_path  # noqa: E402

# (controls, PipeWire, card facts, the driver version they were taken on)
SETS = {
    "ae9": ("ae9_controls_live.json", "pw_ae9_live.json", "ae9_card.json", testing.DRIVER_VERSION),
    "ae5": ("ae5_controls.json", "pw_ae5_live.json", "ae5_card.json", None),
    "ae7": ("ae7_controls.json", "pw_ae7_live.json", "ae7_card.json", None),
}
COUNTS = {"ae9": 76, "ae5": 79, "ae7": 78}   # the AE-5 and AE-7: driver 0.15.1


def load(name):
    with open(fixture_path(name)) as f:
        return json.load(f)


def card_nodes(pw):
    for o in pw:
        props = (o.get("info") or {}).get("props") or {}
        if o.get("type", "").endswith("Node") and "alsa.device" in props:
            yield props


class Fixtures(unittest.TestCase):

    def test_ae9_card_is_on_driver_version(self):
        self.assertEqual(load("ae9_card.json")["version"], testing.DRIVER_VERSION)

    def test_nodes_match_the_cards_pcms(self):
        for key, (_, pw, card, _) in SETS.items():
            with self.subTest(key):
                info = load(card)
                pcms = info["pcms"]
                cards = {p["card"] for p in pcms.values()}
                self.assertEqual(len(cards), 1, "the PCMs are of one card")
                nodes = list(card_nodes(load(pw)))
                self.assertTrue(nodes)
                for n in nodes:
                    stream = "p" if n["api.alsa.pcm.stream"] == "playback" else "c"
                    self.assertIn(f"pcm{n['alsa.device']}{stream}", pcms, n.get("node.name"))
                    self.assertEqual(str(n["alsa.card"]), next(iter(cards)),
                                     "PipeWire and the card facts were taken in one session")

    def test_controls_are_whole(self):
        for key, (controls, _, _, _) in SETS.items():
            with self.subTest(key):
                specs = load(controls)
                self.assertEqual(len(specs), COUNTS[key])
                for s in specs:
                    for f in ("name", "type", "count", "min", "max", "items", "value"):
                        self.assertIn(f, s, s.get("name"))
                    if "db" in s:
                        self.assertEqual(s["type"], 2, f"{s['name']}: dB on an integer only")
                        self.assertEqual(len(s["db"]), 3)

    def test_no_personal_headphone_names(self):   # kit 0.9.0: hp_custom is the user's
        for key, (controls, _, card, _) in SETS.items():
            with self.subTest(key):
                self.assertEqual(load(card)["params"].get("hp_custom", ""), "")
                profile = next(s for s in load(controls) if s["name"] == "Headphone Profile")
                self.assertEqual(profile["items"][-4:], [f"Custom {n}" for n in range(1, 5)])

    def test_ae9_has_its_db_scales(self):
        db = {s["name"]: s["db"] for s in load("ae9_controls_live.json") if "db" in s}
        self.assertEqual(len(db), 20)
        self.assertEqual(db["Master Playback Volume"], [-127.0, 0.5, False])


if __name__ == "__main__":
    unittest.main()
