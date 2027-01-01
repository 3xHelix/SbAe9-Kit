# SPDX-License-Identifier: GPL-2.0-only
"""The AE-5 / AE-5 Plus on our driver (kit 0.7.3): the model row, the fake
card built from a real AE-5 Plus, its PipeWire objects, and waiting("ae5")."""

import os
import shutil
import tempfile
import unittest

from sbae9kit import ae9, boards, testing
from sbae9kit.testing import ae5
from sbae9kit.testing.pipewire import FakePipeWire


class Model(unittest.TestCase):

    def test_supported_and_provisional(self):
        m = boards.MODELS["ae5"]                      # kit 0.7.6: supported (driver 0.15.0)
        self.assertEqual((m.card_id, m.supported, m.provisional, m.driver), ("AE5", True, True, "ae"))
        self.assertEqual(m.subsys, (0x0051, 0x0191))

    def test_features_from_the_driver(self):
        f = boards.MODELS["ae5"].features
        for word in ("lighting", "head_unit", "optical_in", "dsd", "direct_51", "aux_in"):
            self.assertFalse(f[word], word)
        for word in ("line_in", "input_select", "front_mic"):   # kit 0.9.0: driver 0.15.1
            self.assertTrue(f[word], word)
        self.assertEqual(f["lighting_option"], ae5.LED_OPTION)
        self.assertEqual((f["hp_gain"], f["dac_filters"], f["optical_out_max"]), ("software", 3, 96000))
        self.assertEqual(f["direct_rates"][-1], 384000)
        self.assertEqual((f["direct_channels"], f["formats"]), (2, ("S32_LE",)))
        self.assertEqual(f["speaker_codes"], "ae9")
        self.assertTrue(f["encoder"] and f["speaker_setup"])

    def test_the_plus_by_subsystem(self):
        m = boards.MODELS["ae5"]
        plus, plain = (boards.Card(0, "AE5", m, subsystem=s) for s in (0x0191, 0x0051))
        self.assertEqual((plus.name, plus.short), (ae5.PLUS_NAME, "AE-5 Plus"))
        self.assertEqual((plain.name, plain.short), (ae5.NAME, "AE-5"))
        self.assertEqual((plus.key, plus.model.node_prefix), ("ae5", "ae5"))   # shared
        self.assertEqual((boards.Card(0, "AE5", m).name, boards.Card(0, "AE5", m).short),
                         (m.name, m.short))
        self.assertEqual(boards.Card(0, "AE9", boards.MODELS["ae9"], subsystem=0x0071).short, "AE-9")
        self.assertEqual(boards.Card(0, "AE9", boards.MODELS["ae9"], subsystem=0x0071).name,
                         "Sound Blaster AE-9")
        c = boards.Card(0, "Creative", boards.CA0132_MODELS["ae5"], subsystem=0x0191)
        self.assertEqual((c.name, c.short), (ae5.PLUS_NAME, "AE-5 Plus"))

    def test_found_on_our_driver(self):
        root = tempfile.mkdtemp(prefix="kit-ae5-")
        self.addCleanup(shutil.rmtree, root, True)
        old = boards.ROOT
        self.addCleanup(lambda: (setattr(boards, "ROOT", old), boards.refresh()))
        testing.fake_sound_tree(root, (testing.AE5_PLUS_CARD,))
        (c,) = boards.find_cards()
        self.assertEqual((c.key, c.id, c.name, c.short), ("ae5", "AE5", ae5.PLUS_NAME, "AE-5 Plus"))
        self.assertEqual(boards.current(), c)
        (c,) = boards.find_cards(supported_only=False,
                                 card_model={0: ae5.controls()[-1]["items"][0]})
        self.assertEqual((c.key, c.source), ("ae5", "card_model"))


class Controls(unittest.TestCase):

    def test_the_real_cards_controls(self):
        names = [c["name"] for c in ae5.controls(led=False)]
        self.assertEqual(len(names), 79)            # kit 0.9.0: driver 0.15.1
        self.assertEqual(len(ae5.controls()), 82)   # kit 0.10.0: 0.15.3 has the LEDs by default
        for n in ("Headphone Gain", "Card Front Plugged", "Noise Reduction Capture Volume",
                  "Mic Monitor Playback Switch", "Line Out Virtualization Switch",
                  "Direct Mode Switch", "SBX Switch", "Driver Health", "Card Model"):
            self.assertIn(n, names)
        for n in ("PCM Bit Depth", "Head Unit Display", "Head Unit Phantom Power"):
            self.assertNotIn(n, names)
        gain = next(c for c in ae5.controls() if c["name"] == "Headphone Gain")
        self.assertEqual(gain["items"], ["Low", "Normal", "High"])

    def test_driver_0_15_1_inputs(self):          # kit 0.9.0
        f = ae5.FakeAe5Mixer()
        sel = f.controls["Multipurpose Input Select"]
        self.assertEqual(sel.items, ["Microphone", "Line-In", "Front Microphone"])
        self.assertEqual(f.get("Multipurpose Input Select"), 0)
        f.set("Multipurpose Input Select", "Front Microphone")
        self.assertEqual(f.get("Multipurpose Input Select"), 2)
        line = f.controls["Line-In Capture Volume"]
        self.assertEqual((line.min, line.max, f.get("Line-In Capture Volume")), (0, 99, 90))
        self.assertEqual(tuple(f.db_scale("Line-In Capture Volume")), (-90.0, 1.0, True))
        self.assertFalse(f.controls["Front Panel Headphone Plugged"].writable)
        self.assertFalse(f.controls["Card Headphone Plugged"].writable)   # 0.15.1's name
        self.assertNotIn("Card Headphone Headset-out Plugged", f.controls)
        self.assertNotIn("Custom 1", ae5.controls()[0]["items"])
        profile = next(c for c in ae5.controls() if c["name"] == "Headphone Profile")
        self.assertEqual(profile["items"][-4:], ["Custom 1", "Custom 2", "Custom 3", "Custom 4"])

    def test_leds_are_opt_in(self):                # kit 0.9.0: ae5_led=1 (to 0.15.2)
        names = {c["name"] for c in ae5.controls(led=False)}
        led = ae5.FakeAe5Mixer(led=True)
        self.assertEqual(set(led.controls) - names,
                         {"AE-5 On-Card LEDs", "LED Switch", "LED Brightness"})
        self.assertFalse(names & {"AE-5 On-Card LEDs", "LED Switch", "LED Brightness"})
        leds = led.controls["AE-5 On-Card LEDs"]
        self.assertEqual((leds.count, leds.iface), (15, 0))     # R G B x 5, CARD
        led.set_bytes("AE-5 On-Card LEDs", bytes([255, 0, 0]))
        self.assertEqual(led.get_bytes("AE-5 On-Card LEDs")[:4], bytes([255, 0, 0, 0]))
        self.assertEqual(led.controls["LED Brightness"].max, 100)
        specs = ae5.controls(led=True)              # the driver's order: numids 17-19
        self.assertEqual([s["name"] for s in specs[15:20]],
                         ["Line Out Virtualization Switch", "AE-5 On-Card LEDs", "LED Switch",
                          "LED Brightness", "Card Answering"])
        self.assertEqual(led.controls["LED Switch"].numid, 18)
        self.assertEqual((led.get("LED Switch"), led.get("LED Brightness")), (True, 100))
        self.assertEqual(led.get_bytes("AE-5 On-Card LEDs")[3:], bytes(12))
        self.assertEqual(specs[-1]["name"], "Card Model")
        self.assertEqual(ae5.controls()[-1]["name"], "Card Model")    # unchanged
        self.assertEqual(ae5.card_info(driver="0.15.1")["params"]["ae5_led"], "N")
        self.assertEqual(ae5.card_info(led=True, driver="0.15.1")["params"]["ae5_led"], "Y")
        self.assertEqual(len(ae5.card_info()["params"]), 28)       # 0.15.1's 28 options
        self.assertNotIn("LED Switch", ae5.FakeAe5Mixer(driver="0.15.1").controls)

    def test_driver_0_15_3(self):                  # kit 0.10.0: the default
        f = ae5.FakeAe5Mixer()
        self.assertEqual((f.get("LED Switch"), f.get("LED Brightness")), (True, 100))
        self.assertEqual(f.get_bytes("AE-5 On-Card LEDs"), bytes(15))
        self.assertNotIn("LED Switch", ae5.FakeAe5Mixer(led=False).controls)   # ae5_led=0
        info = ae5.card_info()
        self.assertEqual((info["version"], info["params"]["ae5_led"]), ("0.15.3", "Y"))
        self.assertEqual(ae5.card_info(led=False)["params"]["ae5_led"], "N")
        self.assertFalse(any(c.inactive for c in f.controls.values()))    # nothing greyed
        f.set("Direct Mode Switch", True)
        self.assertFalse(any(c.inactive for c in f.controls.values()))
        f.set("SBX Switch", not f.get("SBX Switch"))
        self.assertEqual(f.writes[-1][0], "SBX Switch")
        before = f.get("SBX Switch")
        f.set("SBX Switch", not before)
        self.assertEqual(f.get("SBX Switch"), before)                 # the AE-5 keeps the lock
        self.assertTrue(ae5.FakeAe5Mixer(driver="0.15.1").greys)

    def test_driver_0_15_0(self):                  # kit 0.9.0: apps test both drivers
        old = ae5.controls(driver="0.15.0")
        names = [s["name"] for s in old]
        self.assertEqual(len(names), 76)
        self.assertIn("Card Headphone Headset-out Plugged", names)
        for n in ae5.NEW_IN_0_15_1 + ("Card Headphone Plugged",):
            self.assertNotIn(n, names)
        f = ae5.FakeAe5Mixer(driver="0.15.0")
        self.assertNotIn("Multipurpose Input Select", f.controls)
        info = ae5.card_info(driver="0.15.0")
        self.assertEqual((info["version"], len(info["params"])), ("0.15.0", 24))
        self.assertEqual(len(ae5.card_info()["params"]), 28)
        with self.assertRaises(ValueError):
            ae5.controls(led=True, driver="0.15.0")
        with self.assertRaises(ValueError):
            ae5.card_info(driver="0.14.2")

    def test_card_model(self):
        self.assertEqual(ae5.FakeAe5Mixer().controls["Card Model"].items, [ae5.PLUS_NAME])
        self.assertEqual(ae5.FakeAe5Mixer(plus=False).controls["Card Model"].items, [ae5.NAME])
        self.assertEqual(boards.model_by_name(ae5.PLUS_NAME).key, "ae5")

    def test_driver_rules_as_the_ae9(self):       # drivers before 0.15.3
        f = ae5.FakeAe5Mixer(driver="0.15.1")
        self.assertTrue(f.controls["FX Surround Switch"].inactive)     # SBX off
        f.set("SBX Switch", True)
        self.assertFalse(f.controls["FX Surround Switch"].inactive)
        f.set("Direct Mode Switch", True)
        self.assertTrue(f.controls["SBX Switch"].inactive)

    def test_card_info(self):
        info = ae5.card_info()
        self.assertEqual((info["card_id"], info["params"]["ae5"]), ("AE5", "1"))
        self.assertEqual(sorted(info["pcms"]), ["pcm0c", "pcm0p", "pcm2c", "pcm4p"])
        self.assertEqual(info["pcms"]["pcm4p"]["id"], "AE-5 Optical Out")


class PipeWire(unittest.TestCase):

    def test_listen_only_apps_never_load_the_mixer(self):
        # AudioMon uses pw_objects() and card_info() and must not load
        # sbae9kit.mixer (libasound) (kit 0.7.7)
        import subprocess
        import sys
        code = ("import sys; from sbae9kit.testing import ae5; ae5.pw_objects(); ae5.card_info(); "
                "print(sorted(m for m in sys.modules if m.endswith('mixer')))")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True,
                             text=True, timeout=30).stdout.strip()
        self.assertEqual(out, "[]")

    def test_profile_nodes(self):
        objs = ae5.pw_objects(index=1)
        nodes = {o["info"]["props"]["node.name"]: o["info"]["props"] for o in objs
                 if o["type"] == "PipeWire:Interface:Node"}
        self.assertEqual(set(nodes), {ae5.SINK, ae5.OPTICAL_OUT, ae5.MIC, ae5.WHAT_U_HEAR})
        self.assertEqual(nodes[ae5.OPTICAL_OUT]["api.alsa.path"], "hw:1,4")
        self.assertEqual(nodes[ae5.WHAT_U_HEAR]["alsa.device"], 2)
        for p in nodes.values():
            self.assertEqual((p["alsa.id"], p["alsa.card"]), ("AE5", 1))
            self.assertNotIn("AE-9", " ".join(str(v) for v in p.values()))
            self.assertTrue(ae9.is_our_card(p))

    def test_formats_and_rates(self):
        nodes = {o["info"]["props"]["node.name"]: o["info"] for o in ae5.pw_objects()
                 if o["type"] == "PipeWire:Interface:Node"}
        rates = {n: i["params"]["EnumFormat"][0]["rate"] for n, i in nodes.items()}
        # the real rc1 nodes' ranges (kit 0.7.5; 0.7.4 guessed 384 kHz / 44.1 kHz)
        self.assertEqual((rates[ae5.SINK]["min"], rates[ae5.SINK]["max"]), (44100, 96000))
        self.assertEqual(rates[ae5.OPTICAL_OUT]["max"], 96000)
        self.assertEqual((rates[ae5.MIC]["min"], rates[ae5.MIC]["max"]), (16000, 96000))
        self.assertEqual(rates[ae5.WHAT_U_HEAR]["max"], 48000)
        f = boards.MODELS["ae5"].features            # the model's lists fit the ranges
        mic = rates[ae5.MIC]
        self.assertEqual([r for r in f["mic_rates"] if mic["min"] <= r <= mic["max"]], list(f["mic_rates"]))
        for i in nodes.values():
            self.assertEqual(i["params"]["EnumFormat"][0]["position"], ["FL", "FR"])
            self.assertIn("Props", i["params"])
        # copies: changing one doesn't touch the next
        nodes[ae5.SINK]["params"]["EnumFormat"][0]["rate"]["max"] = 1
        again = ae5.pw_objects()
        self.assertEqual(again[1]["info"]["params"]["EnumFormat"][0]["rate"]["max"], 96000)

    def test_real_descriptions_and_plain_ae5(self):
        props = [o["info"]["props"] for o in ae5.pw_objects(plus=False, index=2, pci="0000_0a_00.0")]
        self.assertEqual([p.get("node.description") for p in props[1:]],
                         ["AE-5 Analog Out", "AE-5 Optical Out", "AE-5 Mic In", "AE-5 What U Hear"])
        self.assertEqual(props[1]["node.name"], "alsa_output.pci-0000_0a_00.0.analog-stereo")
        self.assertEqual((props[1]["alsa.card_name"], props[2]["api.alsa.path"]),
                         (ae5.NAME, "hw:2,4"))
        self.assertEqual(ae5.card_info(driver="0.15.1")["version"], "0.15.1")   # kit 0.9.0
        from sbae9kit import ae9
        self.assertEqual(ae9.version_tuple(ae5.card_info()["version"])[:3], (0, 15, 3))

    def test_fallback_is_the_real_pair(self):
        objs = ae5.pw_objects(profile=False)
        names = [o["info"]["props"].get("node.name") for o in objs]
        self.assertEqual(names[1:], [ae5.FALLBACK_SINK, ae5.FALLBACK_SOURCE])

    def test_into_the_fake_graph(self):
        pw = FakePipeWire(card=False)
        ids = pw.add_card_objects(ae5.pw_objects())
        self.assertEqual(len(ids), 4)
        self.assertEqual(len(pw.ports(ids[ae5.SINK])), 4)          # playback + monitor
        mic = pw.objects[ids[ae5.MIC]]["info"]["params"]["EnumFormat"][0]   # params kept (0.7.4)
        self.assertEqual(mic["rate"]["max"], 96000)


class Waiting(unittest.TestCase):

    def root(self):
        root = tempfile.mkdtemp(prefix="kit-ae5w-")
        self.addCleanup(shutil.rmtree, root, True)
        return root

    def pci(self, root, slot, subsys, driver=None):
        d = os.path.join(root, "sys", "bus", "pci", "devices", slot)
        os.makedirs(d)
        for f, v in (("vendor", 0x1102), ("device", 0x0012), ("subsystem_vendor", 0x1102),
                     ("subsystem_device", subsys)):
            with open(os.path.join(d, f), "w") as fh:
                fh.write(f"0x{v:04x}\n")
        if driver:
            drv = os.path.join(root, "sys", "bus", "pci", "drivers", driver)
            os.makedirs(drv, exist_ok=True)
            os.symlink(drv, os.path.join(d, "driver"))

    def test_states(self):
        root = self.root()
        self.assertIsNone(boards.waiting("ae5", root))
        self.pci(root, "0000:05:00.0", 0x0191, "snd_hda_intel")
        self.assertEqual(boards.waiting("ae5", root), "kernel")
        self.assertIsNone(boards.waiting("ae7", root))
        text, command, reboot = boards.AE5_WAITING["kernel"]
        self.assertEqual((command, reboot), ("sudo ae9-ae5-enable", True))
        self.assertIn("AE-5", text)
        self.assertTrue(text.startswith("The AE-5 is on the kernel's own driver, which runs it"))
        self.assertNotIn(":", text)          # kit 0.9.0: a choice, not a fault

    def test_ours_or_unbound(self):
        root = self.root()
        self.pci(root, "0000:05:00.0", 0x0051, boards.DRIVER)
        self.assertIsNone(boards.waiting("ae5", root))
        root = self.root()
        self.pci(root, "0000:05:00.0", 0x0051)
        self.assertEqual(ae9.waiting("ae5", root), "unbound")

    def test_a_recon3d_is_not_an_ae5(self):
        root = self.root()
        self.pci(root, "0000:05:00.0", 0x0013, "snd_hda_intel")
        self.assertIsNone(boards.waiting("ae5", root))

    def test_unknown_model(self):
        with self.assertRaises(ValueError):
            boards.waiting("ae9")


if __name__ == "__main__":
    unittest.main()
