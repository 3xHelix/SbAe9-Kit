# SPDX-License-Identifier: GPL-2.0-only
"""The AE-7 on our driver (kit 0.9.2): the fake card built from a real AE-7
on driver 0.15.1, its PipeWire objects and card facts, against the model row."""

import os
import subprocess
import sys
import unittest

from sbae9kit import ae9, boards
from sbae9kit.mixer import AlsaError
from sbae9kit.testing import ae5, ae7
from sbae9kit.testing.pipewire import FakePipeWire


class Controls(unittest.TestCase):

    def test_the_real_cards_controls(self):
        names = [c["name"] for c in ae7.controls()]
        self.assertEqual(len(names), 78)
        for n in ("Headphone Gain", "Multipurpose Input Select", "Line-In Capture Volume",
                  "Noise Reduction Capture Volume", "Head Unit Output", "Direct Mode Switch",
                  "SBX Switch", "Driver Health", "Card Model", ae7.JACK):
            self.assertIn(n, names)
        for n in ("PCM Bit Depth", "Head Unit Display", "Head Unit Auto Switch",
                  "Head Unit Phantom Power", "Front Panel Headphone Plugged",
                  "Card Headphone Plugged", "AE-5 On-Card LEDs"):
            self.assertNotIn(n, names)

    def test_as_the_ae5_but_its_own_jack(self):
        # SBAE9, 2026-12-30: each card keeps Creative's name for its jack
        a7 = {c["name"] for c in ae7.controls()}
        a5 = {c["name"] for c in ae5.controls(led=False)}
        self.assertEqual(a7 - a5, {ae7.JACK})
        self.assertEqual(a5 - a7, {"Card Headphone Plugged", "Front Panel Headphone Plugged"})

    def test_items_the_apps_read(self):
        f = ae7.FakeAe7Mixer()
        c = f.controls
        self.assertEqual(c["Card Model"].items, [ae7.NAME])
        self.assertEqual(c["Multipurpose Input Select"].items, ["Microphone", "Line-In"])
        self.assertEqual(c["Head Unit Output"].items, ["Speakers", "Headphones"])
        self.assertEqual(c["Headphone Gain"].items, ["Low", "Normal", "High"])
        self.assertEqual(c["Speaker Config"].items, ["2.0", "2.1", "4.0", "4.1", "5.1"])
        self.assertEqual(boards.model_by_name(ae7.NAME).key, "ae7")

    def test_matches_the_model(self):
        names = {c["name"] for c in ae7.controls()}
        f = boards.MODELS["ae7"].features
        self.assertFalse(f["head_unit"] or f["front_mic"] or f["lighting"])
        self.assertTrue(f["line_in"] and f["input_select"])
        self.assertEqual(f["hp_gain"], "software")
        self.assertIn("Headphone Gain", names)
        dac = next(c for c in ae7.controls() if c["name"] == "DAC Filter")
        self.assertEqual(len(dac["items"]), f["dac_filters"])

    def test_driver_rules(self):                  # drivers before 0.15.3
        f = ae7.FakeAe7Mixer(greys=True)
        self.assertTrue(f.controls["FX Surround Switch"].inactive)     # SBX off
        f.set("SBX Switch", True)
        self.assertFalse(f.controls["FX Surround Switch"].inactive)
        f.set("Direct Mode Switch", True)
        self.assertTrue(f.controls["SBX Switch"].inactive)

    def test_driver_0_15_3(self):                 # kit 0.10.0: nothing greyed, SBX still locked
        f = ae7.FakeAe7Mixer()
        self.assertFalse(any(c.inactive for c in f.controls.values()))
        f.set("SBX Switch", False)
        f.set("Direct Mode Switch", True)
        self.assertFalse(any(c.inactive for c in f.controls.values()))
        f.set("SBX Switch", True)
        self.assertFalse(f.get("SBX Switch"))                          # the AE-7 keeps the lock

    def test_hp_virt_stays_on(self):
        f = ae7.FakeAe7Mixer()
        f.set("Headphone Virtualization Switch", False)
        self.assertTrue(f.get("Headphone Virtualization Switch"))

    def test_read_only(self):
        with self.assertRaises(AlsaError):
            ae7.FakeAe7Mixer().set("Card Model", 0)

    def test_card_info(self):
        info = ae7.card_info()
        self.assertEqual((info["card_id"], info["params"]["ae7"]), ("AE7", "1"))
        self.assertEqual(info["version"], ae7.BUILD)
        self.assertEqual(ae9.version_tuple(info["version"])[:3], (0, 15, 1))
        self.assertEqual(sorted(info["pcms"]), ["pcm0c", "pcm0p", "pcm2c", "pcm4p"])
        self.assertEqual(info["pcms"]["pcm4p"]["id"], "AE-7 Optical Out")
        self.assertEqual(info["params"]["hp_custom"], "")


class PipeWire(unittest.TestCase):

    def test_listen_only_apps_never_load_the_mixer(self):
        code = ("import sys; from sbae9kit.testing import ae7; ae7.pw_objects(); ae7.card_info(); "
                "print(sorted(m for m in sys.modules if m.endswith('mixer')))")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True,
                             text=True, timeout=30).stdout.strip()
        self.assertEqual(out, "[]")

    def nodes(self, **kw):
        return {o["info"]["props"]["node.name"]: o["info"] for o in ae7.pw_objects(**kw)
                if o["type"] == "PipeWire:Interface:Node"}

    def test_profile_nodes(self):
        nodes = self.nodes(index=1)
        self.assertEqual(set(nodes), {ae7.SINK, ae7.OPTICAL_OUT, ae7.MIC, ae7.WHAT_U_HEAR})
        props = {n: i["props"] for n, i in nodes.items()}
        self.assertEqual(props[ae7.OPTICAL_OUT]["api.alsa.path"], "hw:1,4")
        self.assertEqual(props[ae7.WHAT_U_HEAR]["alsa.device"], 2)
        for p in props.values():
            self.assertEqual((p["alsa.id"], p["alsa.card"]), ("AE7", 1))
            self.assertTrue(ae9.is_our_card(p))

    def test_rates(self):
        rates = {n: i["params"]["EnumFormat"][0]["rate"] for n, i in self.nodes().items()}
        self.assertEqual((rates[ae7.SINK]["min"], rates[ae7.SINK]["max"]), (44100, 96000))
        self.assertEqual(rates[ae7.OPTICAL_OUT]["max"], 96000)
        self.assertEqual(rates[ae7.WHAT_U_HEAR]["max"], 48000)
        self.assertEqual(rates[ae7.MIC], 48000)
        self.assertEqual(rates[ae7.OPTICAL_OUT]["max"], boards.MODELS["ae7"].features["optical_out_max"])

    def test_another_slot(self):
        props = [o["info"]["props"] for o in ae7.pw_objects(index=2, pci="0000_0a_00.0")]
        self.assertEqual(props[1]["node.name"], "alsa_output.pci-0000_0a_00.0.analog-stereo")
        self.assertNotIn(ae7.PCI, str(props))
        # copies: changing one doesn't touch the next
        props[1]["node.name"] = "x"
        self.assertEqual(ae7.pw_objects()[1]["info"]["props"]["node.name"], ae7.SINK)

    def test_into_the_fake_graph(self):
        pw = FakePipeWire(card=False)
        ids = pw.add_card_objects(ae7.pw_objects())
        self.assertEqual(len(ids), 4)
        self.assertEqual(len(pw.ports(ids[ae7.SINK])), 4)          # playback + monitor


if __name__ == "__main__":
    unittest.main()
