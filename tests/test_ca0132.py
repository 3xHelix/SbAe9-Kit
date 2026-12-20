# SPDX-License-Identifier: GPL-2.0-only
"""Cards on the kernel's ca0132 driver: opt-in detection and the fake card."""

import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from sbae9kit import ae9, boards, testing as kt  # noqa: E402
from sbae9kit import mixer as alsa  # noqa: E402
from sbae9kit.testing import ca0132  # noqa: E402

BOTH = (boards.AE, boards.CA0132)


class Detection(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.old_root = boards.ROOT
        self.addCleanup(setattr, boards, "ROOT", self.old_root)
        self.addCleanup(boards.refresh)

    def cards(self, *cards, drivers=BOTH):
        kt.fake_sound_tree(self.root, cards)
        return boards.find_cards(drivers=drivers)

    def test_off_by_default(self):
        kt.fake_sound_tree(self.root, (kt.HDMI_CARD, kt.SBZ_CARD, kt.AE9_CARD))
        self.assertEqual([c.key for c in boards.find_cards()], ["ae9"])
        self.assertEqual(boards.current().key, "ae9")

    def test_each_card(self):
        for card, key, source in ((kt.SBZ_CARD, "sbz", "subsys"),
                                  (kt.ZXR_CARD, "zxr", "codec_subsys"),
                                  (kt.R3D_CARD, "r3d", "subsys"),
                                  (kt.R3DI_CARD, "r3di", "subsys"),
                                  (kt.AE5_CA0132, "ae5", "subsys"),
                                  (kt.AE7_CA0132, "ae7", "subsys")):
            with self.subTest(key):
                found = self.cards(card)
                self.assertEqual(len(found), 1)
                c = found[0]
                self.assertEqual((c.key, c.driver, c.source), (key, boards.CA0132, source))
                self.assertIs(c.model, boards.CA0132_MODELS[key])
                self.assertEqual(c.id, card[0])
                self.assertTrue(c.model.provisional)

    def test_ours_are_ae(self):
        c = self.cards(kt.AE9_CARD)[0]
        self.assertEqual(c.driver, boards.AE)
        self.assertIsNone(c.codec_subsystem)

    def test_two_drivers(self):
        found = self.cards(kt.AE9_CARD, kt.HDMI_CARD, kt.SBZ_CARD)
        self.assertEqual([(c.index, c.key, c.driver) for c in found],
                         [(0, "ae9", "ae"), (2, "sbz", "ca0132")])
        self.assertEqual(boards.find_card(prefer="sbz", drivers=BOTH).index, 2)

    def test_two_ca0132_cards_get_their_own_ids(self):
        found = self.cards(kt.SBZ_CARD, kt.AE5_CA0132)
        self.assertEqual([c.id for c in found], ["Creative", "Creative_1"])
        self.assertTrue(found[1].has_pcm("1p"))

    def test_ca0132_only(self):
        found = self.cards(kt.AE9_CARD, kt.SBZ_CARD, drivers=(boards.CA0132,))
        self.assertEqual([c.key for c in found], ["sbz"])

    def test_unknown_family(self):
        kt.fake_sound_tree(self.root, (kt.AE9_CARD,))
        with self.assertRaises(ValueError):
            boards.find_cards(drivers=("ae", "emu10k1"))

    def test_zxr_by_its_codec(self):
        c = self.cards(kt.ZXR_CARD)[0]
        self.assertEqual(c.codec_subsystem, 0x11020033)
        self.assertFalse(c.has("input_select"))
        self.assertEqual(c.features["hp_gain"], "zxr_600")

    def test_dbpro_alone_is_no_card(self):
        dbpro = kt.ZXR_CARD[:6] + (({"name": "CA0132", "subsystem": 0x1102003f},),)
        self.assertEqual(self.cards(dbpro), [])

    def test_codec_subsystem_when_sysfs_has_none(self):
        no_pci = kt.R3D_CARD[:3] + (None,) + kt.R3D_CARD[4:]
        c = self.cards(no_pci)[0]
        self.assertEqual((c.key, c.source, c.subsystem), ("r3d", "codec_subsys", None))

    def test_not_ca0132(self):
        other = kt.SBZ_CARD[:6] + (({"name": "ALC1220", "vendor": 0x10ec0a20,
                                     "subsystem": 0x11020023},),)
        no_codec = kt.SBZ_CARD[:6]
        unknown = kt.SBZ_CARD[:3] + ((0x1028, 0x0685),) + kt.SBZ_CARD[4:6] + (
            ({"name": "CA0132", "subsystem": 0x10280685},),)   # an Alienware laptop
        for card in (other, no_codec, unknown, kt.HDMI_CARD, kt.AE7_INTREE):
            with self.subTest(card[2]):
                self.assertEqual(self.cards(card), [])

    def test_ae7_on_ca0132_and_ae7_waiting(self):
        # the app decides what to make of both answers
        found = self.cards(kt.AE7_CA0132)
        self.assertEqual(found[0].key, "ae7")
        kt.fake_ae7_pci(self.root, driver="snd_hda_intel")
        self.assertEqual(boards.ae7_waiting(), "kernel")

    def test_identify(self):
        self.assertEqual(boards.ca0132_identify((0x1102, 0x0023), 0x11020023)[0].key, "sbz")
        self.assertEqual(boards.ca0132_identify((0x1102, 0x0023), 0x11020033)[0].key, "zxr")
        self.assertEqual(boards.ca0132_identify((0x1102, 0x0071), 0x11020071), (None, None))
        self.assertEqual(boards.ca0132_identify(None, None), (None, None))

    def test_models_stay_apart(self):
        # MODELS (ours) is unchanged: name and PipeWire lookups never see ca0132's
        self.assertEqual(set(boards.MODELS), {"ae9", "ae7", "ae5"})
        self.assertTrue(all(m.driver == boards.AE for m in boards.MODELS.values()))
        self.assertTrue(all(m.driver == boards.CA0132 for m in boards.CA0132_MODELS.values()))
        self.assertEqual(set(boards.CA0132_QUIRKS.values()) | {"zxr"}, set(ca0132.MODELS))
        self.assertEqual(set(boards.CA0132_MODELS), set(ca0132.MODELS))


class Controls(unittest.TestCase):
    def names(self, model, **kw):
        return [s["name"] for s in ca0132.controls(model, **kw)]

    def test_every_model(self):
        for m in ca0132.MODELS:
            with self.subTest(m):
                names = self.names(m)
                for n in ("Master Playback Volume", "Enable OutFX Playback Switch",
                          "FX: Equalizer Preset Switch", "EQ Band9 Playback Volume",
                          "Output Select", "VoiceFX Capture Switch", "What U Hear Capture Switch"):
                    self.assertIn(n, names)
                self.assertFalse(any(s["inactive"] for s in ca0132.controls(m)))

    def test_per_quirk(self):
        self.assertNotIn("Input Source", self.names("zxr"))
        self.assertIn("ZxR: 600 Ohm Gain", self.names("zxr"))
        self.assertNotIn("IEC958 Playback Switch", self.names("zxr"))
        for m in ("ae5", "ae7"):
            self.assertIn("AE-5: Headphone Gain", self.names(m))
            self.assertIn("AE-5: Sound Filter", self.names(m))
        self.assertNotIn("AE-5: Headphone Gain", self.names("sbz"))
        self.assertIn("AE-5 LED Strip", self.names("ae5"))
        self.assertNotIn("AE-5 LED Strip", self.names("ae5", led_strip=False))
        self.assertNotIn("AE-5 LED Strip", self.names("ae7"))
        self.assertIn("FX: Echo Cancellation Capture Switch", self.names("r3di"))
        self.assertNotIn("FX: Echo Cancellation Capture Switch", self.names("sbz"))
        self.assertIn("IEC958 Capture Switch", self.names("sbz"))
        self.assertNotIn("IEC958 Capture Switch", self.names("ae5"))
        with self.assertRaises(ValueError):
            ca0132.controls("ae9")

    def test_double_space_items(self):
        f = ca0132.FakeCa0132Mixer("ae5")
        self.assertEqual(f.controls["AE-5: Headphone Gain"].items[0], "Low (16-31  Ohms)")

    def test_led_strip_is_a_card_control(self):
        f = ca0132.FakeCa0132Mixer("ae5")
        self.assertEqual(f.controls["AE-5 LED Strip"].iface, alsa.IFACE_CARD)
        self.assertEqual(f.controls["AE-5 LED Strip"].count, 300)

    def test_channel_maps(self):
        f = ca0132.FakeCa0132Mixer("sbz")
        maps = {(c.name, c.device, c.count) for c in f.by_numid.values() if "Channel Map" in c.name}
        self.assertEqual(maps, {("Playback Channel Map", 0, 6), ("Playback Channel Map", 1, 2),
                                ("Capture Channel Map", 2, 2), ("Capture Channel Map", 1, 2)})
        self.assertEqual(f.controls["Playback Channel Map"].device, 0)

    def test_no_driver_rules(self):
        f = ca0132.FakeCa0132Mixer("sbz")
        f.set("EQ Band0 Playback Volume", 30)
        f.set("FX: Surround Playback Switch", True)
        self.assertEqual(f.get("EQ Band0 Playback Volume"), 30)
        self.assertFalse(any(c.inactive for c in f.by_numid.values()))
        self.assertEqual(f.read_events()[-1][1], alsa.EVENT_MASK_VALUE)

    def test_start_values(self):
        f = ca0132.FakeCa0132Mixer("sbz")
        self.assertFalse(f.get("FX: Surround Playback Switch"))
        self.assertTrue(f.get("FX: Crystalizer Playback Switch"))
        self.assertEqual(f.get("Wedge Angle Capture Volume"), 10)
        self.assertEqual(f.get("FX: X-Bass Crossover Playback Volume"), 8)

    def test_ae7_input_source_takes_two(self):
        f = ca0132.FakeCa0132Mixer("ae7")
        self.assertEqual(len(f.controls["Input Source"].items), 3)
        f.read_events()
        f.set("Input Source", "Front Microphone")
        self.assertEqual(f.get("Input Source"), 0)
        self.assertEqual(f.read_events(), [])
        self.assertEqual(f.writes[-1], ("Input Source", "Front Microphone"))
        f.set("Input Source", "Line In")
        self.assertEqual(f.get("Input Source"), 1)
        g = ca0132.FakeCa0132Mixer("sbz")
        g.set("Input Source", 2)
        self.assertEqual(g.get("Input Source"), 2)

    def test_past_the_items(self):
        f = ca0132.FakeCa0132Mixer("sbz")
        f.set("Output Select", 5)
        self.assertEqual(f.get("Output Select"), 0)

    def test_channel_0_as_the_real_get(self):
        f = ca0132.FakeCa0132Mixer("sbz")
        self.assertEqual(f.get("Capture Volume"), 99)      # Capture starts at the top
        self.assertIs(f.get("Capture Switch"), True)
        self.assertEqual(f.get_all("What U Hear Capture Volume"), [90, 90])
        self.assertEqual(f.get_all("LFE Playback Volume"), [90])
        f.set("Front Playback Volume", 40)                 # every channel, as the real set()
        self.assertEqual(f.get_all("Front Playback Volume"), [40, 40])
        f.set("Front Playback Switch", False)
        self.assertEqual(f.get_all("Front Playback Switch"), [False, False])

    def test_set_clamps_and_refuses_as_the_real_one(self):
        f = ca0132.FakeCa0132Mixer("ae5")
        f.set("EQ Band0 Playback Volume", 99)
        self.assertEqual(f.get("EQ Band0 Playback Volume"), 48)
        self.assertEqual(f.writes[-1], ("EQ Band0 Playback Volume", 99))
        f.set("Bass Redirection Crossover", 0)
        self.assertEqual(f.get("Bass Redirection Crossover"), 1)
        for name in ("AE-5 LED Strip", "IEC958 Playback Default"):
            with self.assertRaises(TypeError):
                f.set(name, 1)

    def test_lost_card_still_raises(self):
        f = ca0132.FakeCa0132Mixer("ae7")
        f.lose_card()
        with self.assertRaises(alsa.CardLost):
            f.set("Input Source", 2)


class RealAe5(unittest.TestCase):
    """What a real AE-5 Plus on the kernel's driver showed (kit 0.7.3)."""

    def test_amps_jacks_and_iec958(self):
        specs = {(c["name"], c.get("index", 0)): c for c in ca0132.controls("ae5", led_strip=False)}
        vol = specs[("Master Playback Volume", 0)]
        self.assertEqual((vol["max"], vol["value"]), (99, 90))
        jacks = [k for k in specs if k[0].endswith(" Jack")]
        self.assertEqual(len(jacks), 9)
        self.assertIn(("SPDIF Phantom Jack", 1), jacks)
        hp = specs[("Headphone Jack", 0)]
        self.assertEqual((hp["iface"], hp["writable"]), (alsa.IFACE_CARD, False))
        self.assertEqual(specs[("IEC958 Playback Default", 0)]["value"][:4], [4, 0, 0, 0])
        self.assertFalse(specs[("IEC958 Playback Switch", 0)]["value"])
        self.assertFalse(specs[("HP/Speaker Auto Detect Playback Switch", 0)]["value"])
        self.assertEqual(len(ca0132.controls("ae5", led_strip=False)), 74)   # the real card's, less 2 softvols

    def test_other_cards_have_no_jacks_yet(self):
        self.assertFalse([c for c in ca0132.controls("sbz") if c["name"].endswith(" Jack")])
        self.assertTrue(ca0132.controls("sbz")[12]["value"])   # HP auto detect: unknown, on

    def test_the_jacks_are_read_only(self):
        f = ca0132.FakeCa0132Mixer("ae5", led_strip=False)
        self.assertIs(f.get("Headphone Jack"), True)


class PipeWireNodes(unittest.TestCase):
    """ae9.is_our_card() with a ca0132 card (kit 0.7.1)."""

    def setUp(self):
        self.sbz = boards.Card(2, "Creative", boards.CA0132_MODELS["sbz"])
        self.objs = ca0132.pw_objects("sbz", index=2, digital=True)

    def props(self, objs):
        return [o["info"]["props"] for o in objs]

    def test_its_own_nodes(self):
        for p in self.props(self.objs):
            with self.subTest(p.get("node.name", p.get("device.name"))):
                self.assertTrue(ae9.is_our_card(p, self.sbz))

    def test_one_card_is_unchanged(self):
        # card=None: our driver's nodes only, as before
        for p in self.props(self.objs):
            self.assertFalse(ae9.is_our_card(p))

    def test_not_hdmi(self):
        for objs in (kt.ca0132.hdmi_objects(), kt.ca0132.hdmi_objects(index=2, card_id="Creative")):
            for p in self.props(objs):
                self.assertFalse(ae9.is_our_card(p, self.sbz))
        same_card = dict(self.props(self.objs)[1], **{"alsa.device": 3})
        self.assertFalse(ae9.is_our_card(same_card, self.sbz))

    def test_not_another_card(self):
        other = boards.Card(3, "Creative_1", boards.CA0132_MODELS["ae5"])
        for p in self.props(self.objs):
            self.assertFalse(ae9.is_our_card(p, other))
        p = self.props(ca0132.pw_objects("ae5", index=3, card_id="Creative_1"))[1]
        self.assertTrue(ae9.is_our_card(p, other))
        self.assertFalse(ae9.is_our_card(p, self.sbz))

    def test_not_our_driver(self):
        ae9_node = {"alsa.driver_name": "snd_hda_codec_creative_ae9", "alsa.id": "AE9",
                    "alsa.device": 0, "api.alsa.path": "hw:3,0"}
        self.assertFalse(ae9.is_our_card(ae9_node, self.sbz))
        card = boards.Card(3, "AE9", boards.MODELS["ae9"])
        self.assertTrue(ae9.is_our_card(ae9_node, card))
        self.assertFalse(ae9.is_our_card(self.props(self.objs)[1], card))

    def test_by_number_without_an_id(self):
        p = {k: v for k, v in self.props(self.objs)[1].items() if k != "alsa.id"}
        self.assertTrue(ae9.is_our_card(p, self.sbz))
        self.assertFalse(ae9.is_our_card(p, boards.Card(5, "Creative", boards.CA0132_MODELS["sbz"])))
        self.assertTrue(ae9.is_our_card({"api.alsa.path": "hw:Creative,2"}, self.sbz))
        self.assertFalse(ae9.is_our_card({"api.alsa.path": "hw:Creative_1,0"}, self.sbz))

    def test_virtual_nodes_never(self):
        p = dict(self.props(self.objs)[1], **{"node.virtual": True})
        self.assertFalse(ae9.is_our_card(p, self.sbz))

    def test_in_fake_pipewire(self):
        pw = kt.FakePipeWire()
        ids = pw.add_card_objects(self.objs + ca0132.hdmi_objects())
        mine = [n for n, i in ids.items() if ae9.is_our_card(pw.props(i), self.sbz)]
        self.assertEqual(len(mine), 3)
        self.assertFalse(any("hdmi" in n for n in mine))
        self.assertEqual(len(pw.ports(ids["alsa_input.pci-0000_07_00.0.analog-stereo"])), 2)
        pw.card_present(False)                 # the AE-9 goes; the other card stays
        self.assertIsNotNone(pw.node("alsa_output.pci-0000_07_00.0.analog-stereo"))


if __name__ == "__main__":
    unittest.main()
