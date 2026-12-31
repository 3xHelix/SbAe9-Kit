# SPDX-License-Identifier: GPL-2.0-only
"""The kit on its own: AE-9 detection, desktop plumbing, Glass, palettes,
and the vendoring check. Run: python3 -m unittest discover -s tests"""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from sbae9kit import ae9, desktop, glass, palettes, vendor  # noqa: E402

SINK = {"node.name": "alsa_output.pci-0000_06_00.0.analog-stereo", "media.class": "Audio/Sink",
        "alsa.card_name": "Sound Blaster AE-9", "api.alsa.path": "hw:3,0"}
MIC = {"node.name": "alsa_input.pci-0000_06_00.0.analog-stereo", "alsa.card_name": "Sound Blaster AE-9",
       "node.description": "AE-9 Head Unit Mic / Aux", "api.alsa.path": "hw:3,0"}
OPTICAL = {"node.name": "alsa_input.ae9_optical", "api.alsa.path": "hw:AE9,1",
           "node.description": "AE-9 Optical In"}
WUH = {"node.name": "alsa_input.ae9_what_u_hear", "api.alsa.path": "hw:AE9,2",
       "node.description": "AE-9 What U Hear"}
OTHER = {"node.name": "alsa_output.usb-Burr-Brown_from_TI_USB_Audio_CODEC-00.analog-stereo",
         "alsa.card_name": "USB Audio CODEC", "api.alsa.path": "hw:1"}
METER = {"node.name": "sbae9-audiomon.ae9.monitor", "media.class": "Stream/Input/Audio"}


class Ae9Test(unittest.TestCase):
    def test_finds_the_card_by_name_never_by_pci(self):
        for props in (SINK, MIC, OPTICAL, WUH, {"alsa.driver_name": "snd_hda_codec_creative_ae9"},
                      {"object.path": "alsa:pcm:AE9:0:playback"}, {"alsa.id": "AE9"}):
            self.assertTrue(ae9.is_ae9(props), props)
        self.assertFalse(ae9.is_ae9(OTHER))
        self.assertFalse(ae9.is_ae9({"api.alsa.path": "hw:3,0", "node.name": "alsa_output.pci-0000_06_00.0"}))

    def test_the_apps_own_nodes_are_not_the_card(self):
        self.assertFalse(ae9.is_ae9(METER))

    def test_virtual_nodes_named_after_the_card_are_not_the_card(self):
        # the driver's WebRTC voice config: an echo-cancel pair named "AE-9 Voice ..."
        voice = {"node.name": "ae9_voice", "node.description": "AE-9 Voice (WebRTC)",
                 "media.class": "Audio/Source", "node.virtual": True}
        ref = {"node.name": "ae9_voice_ref", "media.class": "Audio/Sink", "node.virtual": "true"}
        self.assertFalse(ae9.is_ae9(voice))
        self.assertFalse(ae9.is_ae9(ref))
        self.assertTrue(ae9.is_ae9(dict(SINK, **{"node.virtual": False})))

    def test_input_kinds(self):
        self.assertEqual(ae9.input_kind(MIC), "mic")
        self.assertEqual(ae9.input_kind(OPTICAL), "optical_in")
        self.assertEqual(ae9.input_kind(WUH), "what_u_hear")
        self.assertEqual(ae9.input_kind({"node.name": "x", "api.alsa.path": "hw:AE9,2"}), "what_u_hear")
        self.assertEqual(ae9.input_kind({"node.name": "alsa_input.ae9_rear_rca"}), "rear_rca")
        self.assertEqual(ae9.input_kind({"node.name": "x", "api.alsa.path": "hw:AE9,3"}), "rear_rca")
        self.assertEqual(ae9.input_kind({"node.name": "x", "node.description": "AE-9 Rear RCA In"}), "rear_rca")
        self.assertEqual(ae9.input_kind({"node.name": "alsa_input.foo.iec958-stereo"}), "optical_in")

    def test_output_kinds(self):
        self.assertEqual(ae9.output_kind({"node.name": "alsa_output.pci-0000_06_00.0.analog-stereo"}), "main")
        self.assertEqual(ae9.output_kind({"node.name": "alsa_output.pci-0000_06_00.0.analog-surround-51"}), "main")
        self.assertEqual(ae9.output_kind({"node.name": "alsa_output.pci-0000_06_00.0.optical_out"}), "optical_out")
        self.assertEqual(ae9.output_kind({"node.name": "alsa_output.ae9_optical"}), "optical_out")
        self.assertEqual(ae9.output_kind({"node.name": "x", "api.alsa.path": "hw:AE9,4"}), "optical_out")
        self.assertEqual(ae9.output_kind({"node.name": "x", "node.description": "AE-9 Optical Out"}), "optical_out")

    def test_versions_and_hw_params(self):
        self.assertTrue(ae9.driver_at_least(0, 9, 1, version="0.9.2"))
        self.assertFalse(ae9.driver_at_least(0, 9, 1, version="0.8.0"))
        self.assertFalse(ae9.driver_at_least(0, 1, version="junk"))
        self.assertEqual(ae9.parse_hw_params("access: RW\nformat: S32_LE\nchannels: 6\nrate: 48000 (48000/1)\n"),
                         (48000, 6))
        self.assertIsNone(ae9.parse_hw_params("closed\n"))

    def test_reload_notice(self):
        from sbae9kit import testing
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "ae9-reload")
        self.assertFalse(ae9.reload_notice_active(path))                 # no notice
        testing.write_reload_notice(path)                                 # this PID: alive
        self.assertTrue(ae9.reload_notice_active(path))
        testing.write_reload_notice(path, pid=testing.dead_pid())         # stale
        self.assertFalse(ae9.reload_notice_active(path))
        testing.write_reload_notice(path, pid="")                         # empty: counts by mtime
        self.assertTrue(ae9.reload_notice_active(path))
        mtime = os.stat(path).st_mtime
        self.assertFalse(ae9.reload_notice_active(path, now=mtime + ae9.RELOAD_NOTICE_MAX_S))
        testing.write_reload_notice(path, pid="", age_s=ae9.RELOAD_NOTICE_MAX_S + 1)
        self.assertFalse(ae9.reload_notice_active(path))
        with open(path, "w") as f:
            f.write("junk\n")                                             # unreadable: like empty
        self.assertTrue(ae9.reload_notice_active(path))
        os.remove(path)
        self.assertFalse(ae9.reload_notice_active(path))

        old = os.environ.get("XDG_RUNTIME_DIR")
        self.addCleanup(lambda: os.environ.__setitem__("XDG_RUNTIME_DIR", old) if old is not None
                        else os.environ.pop("XDG_RUNTIME_DIR", None))
        os.environ["XDG_RUNTIME_DIR"] = tmp
        self.assertEqual(ae9.reload_notice_path(), path)
        os.environ.pop("XDG_RUNTIME_DIR")
        self.assertEqual(ae9.reload_notice_path(), f"/run/user/{os.getuid()}/ae9-reload")


class DesktopTest(unittest.TestCase):
    def test_scale_does_not_stack_over_relaunches(self):
        env = {}
        self.assertEqual(desktop.set_scale("sbae9-sbc", 80, env), 80)
        desktop.set_scale("sbae9-sbc", 80, env)
        self.assertEqual(env["QT_SCALE_FACTOR"], "0.8")
        self.assertIn("SBAE9_SBC_BASE_SCALE_FACTOR", env)
        desktop.set_scale("sbae9-sbc", 100, env)
        self.assertNotIn("QT_SCALE_FACTOR", env)
        env = {"QT_SCALE_FACTOR": "2"}
        desktop.set_scale("sbae9-audiomon", 50, env)
        desktop.set_scale("sbae9-audiomon", 100, env)
        self.assertEqual(env["QT_SCALE_FACTOR"], "2")

    def test_xwayland_choice(self):
        env = {"WAYLAND_DISPLAY": "wayland-1", "DISPLAY": ":0"}
        self.assertTrue(desktop.use_xwayland("sbae9-sbc", True, env, xcb_ok=True))
        self.assertEqual(env["QT_QPA_PLATFORM"], "xcb")
        desktop.use_xwayland("sbae9-sbc", False, env, xcb_ok=True)
        self.assertNotIn("QT_QPA_PLATFORM", env)
        env = {"WAYLAND_DISPLAY": "w", "DISPLAY": ":0", "QT_QPA_PLATFORM": "wayland"}
        desktop.use_xwayland("sbae9-sbc", True, env, xcb_ok=True)
        self.assertEqual(env["QT_QPA_PLATFORM"], "wayland")
        self.assertFalse(desktop.use_xwayland("x", True, {"WAYLAND_DISPLAY": "w"}, xcb_ok=True))
        self.assertFalse(desktop.use_xwayland("x", True, {"DISPLAY": ":0"}, xcb_ok=True))

    def test_qt_argv_and_relaunch_args(self):
        self.assertEqual(desktop.qt_argv("sbae9-audiomon", ["-style", "x"]), ["sbae9-audiomon", "-style", "x"])
        argv = ["-c", "code", "/here", "--scale", "80", "--palette", "helix", "--scale=90", "--glass", "--ae9"]
        self.assertEqual(desktop.relaunch_args(argv, drop=("--scale", "--glass")),
                         ["-c", "code", "/here", "--palette", "helix", "--ae9"])

    def test_app_icon(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        d = tempfile.mkdtemp()
        try:
            from PySide6.QtGui import QImage
            for s in (16, 32):
                QImage(s, s, QImage.Format_ARGB32).save(os.path.join(d, f"myapp-{s}.png"))
            self.assertEqual(sorted(x.width() for x in desktop.app_icon(d, "myapp").availableSizes()), [16, 32])
            self.assertTrue(desktop.app_icon("/nonexistent", "myapp").isNull())
        finally:
            shutil.rmtree(d)


class GlassPaletteTest(unittest.TestCase):
    def test_glass(self):
        self.assertEqual(glass.clamp(5), 30)
        self.assertEqual(glass.clamp(97), 95)
        self.assertEqual(glass.clamp("x"), 70)
        self.assertEqual(glass.surface("#102030", False, 0.7), "#102030")
        self.assertEqual(glass.surface("#102030", True, 0.7), "rgba(16,32,48,0.7)")
        self.assertEqual(glass.surface("#102030", True, 0.7, 0.85), "rgba(16,32,48,0.595)")

    def test_palettes(self):
        self.assertEqual(list(palettes.PALETTES), ["command", "helix", "albino", "wololo"])
        keys = set(palettes.PALETTES["command"])
        for name, p in palettes.PALETTES.items():
            self.assertEqual(set(p), keys, name)          # every palette has every colour
            zones = palettes.meter_zones(name)
            self.assertEqual(len(set(zones)), 3, name)
            hues = [__import__("colorsys").rgb_to_hsv(*(int(z[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0]
                    for z in zones]
            # normal, high and over are different colours, not shades of one
            for a, b in ((0, 1), (1, 2), (0, 2)):
                d = abs(hues[a] - hues[b])
                self.assertGreater(min(d, 1 - d), 0.05, f"{name} zones {a},{b}")
        self.assertIs(palettes.get("nope"), palettes.PALETTES["command"])


class BoardsTest(unittest.TestCase):
    """Card detection (sbae9kit.boards, used through ae9) on fake sound trees."""

    def setUp(self):
        from sbae9kit import boards, testing
        self.boards, self.t = boards, testing
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        old = boards.ROOT
        self.addCleanup(lambda: (setattr(boards, "ROOT", old), boards.refresh()))

    def tree(self, *cards):
        return self.t.fake_sound_tree(self.tmp, cards)

    def test_card_present(self):
        t = self.t
        self.tree(t.HDMI_CARD, t.AE9_CARD)
        self.assertTrue(ae9.card_present())
        self.assertTrue(ae9.card_present("AE9"))
        self.assertFalse(ae9.card_present("AE7"))
        self.tree(t.HDMI_CARD)                    # the driver unloaded: the card is gone
        self.assertFalse(ae9.card_present("AE9"))

    def test_card_model(self):
        t, b = self.t, self.boards
        renamed = ("Studio", "HD-Audio", "HD-Audio at 0xfc004000 irq 45", None,
                   t.AE9_CARD[4], ("0p", "0c"))              # only "Card Model" can name it
        self.tree(t.HDMI_CARD, t.AE9_CARD, t.USB_CARD, renamed, t.AE7_INTREE)
        self.assertEqual(ae9.our_card_numbers(), [1, 3])        # bound to our driver, known or not
        models = t.fake_card_models()
        self.addCleanup(t.real_card_models)
        self.assertEqual(ae9.card_models(), {})                 # a driver before 0.13.0
        self.assertEqual([(c.index, c.source) for c in ae9.detect_cards()], [(1, "card_id")])
        models.update({1: "Sound Blaster AE-9", 3: "Sound Blaster AE-7", 0: "never asked"})
        self.assertEqual(ae9.card_models(), {1: "Sound Blaster AE-9", 3: "Sound Blaster AE-7"})
        self.assertEqual([(c.index, c.id, c.short, c.source) for c in ae9.detect_cards()],
                         [(1, "AE9", "AE-9", "card_model"), (3, "Studio", "AE-7", "card_model")])
        self.assertEqual(ae9.read_card_model(3), "Sound Blaster AE-7")   # ae9's follows the fake
        t.real_card_models()
        self.assertIsNot(b.read_card_model, ae9.read_card_model)

    def test_read_card_model_asks_amixer(self):
        from types import SimpleNamespace
        from unittest import mock
        b = self.boards
        out = ("numid=76,iface=CARD,name='Card Model'\n"
               "  ; type=ENUMERATED,access=r-------,values=1,items=1\n"
               "  ; Item #0 'Sound Blaster AE-9'\n  : values=0\n")
        with mock.patch.object(b.subprocess, "run",
                               return_value=SimpleNamespace(stdout=out, returncode=0)) as run:
            self.assertEqual(b.read_card_model(2), "Sound Blaster AE-9")
        self.assertEqual(run.call_args[0][0][-5:],
                         ["amixer", "-c", "2", "cget", "iface=CARD,name=Card Model"])
        self.assertEqual(run.call_args[1]["env"]["LC_ALL"], "C")
        gone = SimpleNamespace(stdout="amixer: Cannot find the given element from control hw:2\n",
                               returncode=1)
        with mock.patch.object(b.subprocess, "run", return_value=gone):
            self.assertIsNone(b.read_card_model(2))                       # before 0.13.0
        for err in (FileNotFoundError, b.subprocess.TimeoutExpired("amixer", 3)):
            with mock.patch.object(b.subprocess, "run", side_effect=err):
                self.assertIsNone(b.read_card_model(2))

    def test_an_ae7_the_driver_doesnt_run(self):
        t, b, root = self.t, self.boards, self.tmp
        self.boards.ROOT = root
        self.assertIsNone(ae9.ae7_waiting())                       # no PCI devices at all
        t.fake_ae7_pci(root, driver="snd_hda_intel")
        self.assertEqual(ae9.ae7_waiting(), "kernel")              # support off, kernel's driver
        t.fake_ae7_pci(root, driver=None)
        self.assertEqual(ae9.ae7_waiting(), "unbound")             # enabling isn't finished
        t.fake_ae7_pci(root, driver=None, parked=True)
        self.assertEqual(ae9.ae7_waiting(), "parked")              # driver 0.13.0-rc3's park
        os.remove(os.path.join(root, b.AE7_PARK_FILES[0]))         # either park file will do
        self.assertEqual(ae9.ae7_waiting(), "parked")
        t.fake_ae7_pci(root, driver=b.DRIVER, parked=True)
        self.assertIsNone(ae9.ae7_waiting())                       # ours runs it
        t.fake_ae7_pci(root, driver=None)
        self.assertEqual(ae9.ae7_waiting(root), "unbound")         # root= works too
        self.assertEqual(set(ae9.AE7_WAITING), {"kernel", "parked", "unbound", "firmware"})
        self.assertEqual([ae9.AE7_WAITING[k][1:] for k in ("kernel", "parked", "unbound")],
                         [(ae9.AE7_ENABLE, True), (ae9.AE7_ENABLE, True), (ae9.AE7_STATUS, False)])
        self.assertIn("parked", ae9.AE7_WAITING["parked"][0])
        # another Creative device (an AE-9) is never an AE-7
        ae9_dev = t.fake_ae7_pci(root, driver=None, slot="0000:08:00.0")
        with open(os.path.join(ae9_dev, "subsystem_device"), "w") as f:
            f.write("0x0071\n")
        t.fake_ae7_pci(root, driver=b.DRIVER)
        self.assertIsNone(ae9.ae7_waiting())

    def test_the_ae9_as_on_the_real_machine(self):
        t = self.t
        self.tree(t.HDMI_CARD, t.USB_CARD, t.AE9_CARD)
        (c,) = ae9.find_cards()
        self.assertEqual((c.index, c.id, c.short, c.name, c.key, c.subsystem, c.source),
                         (2, "AE9", "AE-9", "Sound Blaster AE-9", "ae9", 0x0071, "card_id"))
        self.assertIn("Sound Blaster AE-9", c.longname)
        self.assertEqual(c.hw(4), "hw:AE9,4")
        self.assertTrue(c.proc.endswith("/proc/asound/AE9"))
        self.assertTrue(c.has_pcm("4p") and c.has_pcm("1c"))
        self.assertFalse(c.has_pcm("5p"))
        self.assertTrue(ae9.has_capture_pcm(1) and ae9.has_capture_pcm(3))   # the fake tree, not the host
        self.assertFalse(ae9.has_capture_pcm(1, card_id="AE7"))
        hw = os.path.join(c.proc, "pcm0p", "sub0")
        os.makedirs(hw)
        with open(os.path.join(hw, "hw_params"), "w") as f:
            f.write("channels: 2\nrate: 96000 (96000/1)\n")
        self.assertEqual(ae9.pcm_open_at("pcm0p"), (96000, 2))
        self.assertTrue(c.has("head_unit"))
        self.assertEqual(str(c.model), "AE-9")
        self.assertIs(ae9.current(), ae9.current())          # cached
        self.assertEqual(ae9.card_id(), "AE9")

    def test_the_ae7(self):
        self.tree(self.t.AE7_CARD)
        c = ae9.current()
        self.assertEqual((c.id, c.short, c.index), ("AE7", "AE-7", 0))
        self.assertTrue(c.model.provisional)
        self.assertFalse(c.has("head_unit") or c.has("optical_in") or c.has("direct_51"))
        self.assertEqual(c.features["hp_gain"], "software")
        self.assertEqual(c.features["optical_out_max"], 96000)  # driver 0.14.0: optical out, to 96 kHz
        self.assertTrue(c.has_pcm("4p") and not c.has("encoder"))  # but no encoder
        self.assertFalse(c.has_pcm("1c"))                     # no optical in
        self.assertEqual(ae9.card_id(), "AE7")

    def test_never_a_card_on_another_driver(self):
        t = self.t
        self.tree(t.HDMI_CARD, t.AE7_INTREE, t.USB_CARD)
        self.assertEqual(ae9.find_cards(), [])
        self.assertIsNone(ae9.current())
        self.assertEqual(ae9.card_id(), "AE9")                # as before detection
        intree = {"node.name": "alsa_output.pci-0000_07_00.0.analog-stereo",
                  "alsa.driver_name": "snd_hda_intel", "alsa.card_name": "Sound Blaster AE-7",
                  "api.alsa.path": "hw:AE7,0"}
        self.assertFalse(ae9.is_our_card(intree))

    def test_no_cards_at_all(self):
        self.tree()
        self.assertEqual(ae9.find_cards(), [])
        self.assertEqual(ae9.card_id(), "AE9")

    def test_two_cards_first_by_index_or_the_pick(self):
        t = self.t
        self.tree(t.AE7_CARD, t.HDMI_CARD, t.AE9_CARD)
        self.assertEqual([c.id for c in ae9.find_cards()], ["AE7", "AE9"])
        self.assertEqual(ae9.find_card().id, "AE7")
        self.assertEqual(ae9.find_card(prefer="ae9").id, "AE9")
        self.assertEqual(ae9.find_card(prefer="AE9").index, 2)
        self.assertEqual(ae9.find_card(prefer="gone").id, "AE7")

    def test_detection_order(self):
        t = self.t
        renamed = ("MyCard",) + t.AE7_CARD[1:]                # id doesn't say: the name does
        self.tree(renamed)
        self.assertEqual((ae9.current().short, ae9.current().source), ("AE-7", "longname"))
        bare = ("X",) + ("HD-Audio", "HD-Audio at 0x0") + t.AE9_CARD[3:]   # only subsys says
        self.tree(bare)
        self.assertEqual((ae9.current().short, ae9.current().source), ("AE-9", "subsys"))
        self.assertEqual(ae9.current().id, "X")
        # a future "Card Model" control comes first
        self.assertEqual(ae9.find_cards(card_model={0: "Sound Blaster AE-7"})[0].source, "card_model")
        self.assertEqual(ae9.identify("AE9", "Sound Blaster AE-7", 0x0081), (ae9.MODELS["ae9"], "card_id"))

    def test_the_ae5_is_supported(self):
        self.tree(self.t.AE5_CARD)                 # kit 0.7.6 (driver 0.15.0)
        (c,) = ae9.find_cards()
        self.assertEqual((c.short, c.model.supported), ("AE-5", True))
        self.assertTrue(c.model.provisional and not c.has("lighting"))   # driver 0.15.0
        self.assertFalse(c.has("dsd"))
        self.assertEqual(c.name, "Sound BlasterX AE-5")
        self.assertEqual(c.model.pci_devices, (0x0012,))
        self.assertEqual(ae9.MODELS["ae9"].pci_devices, (0x0010, 0x0012))

    def test_model_wording(self):
        ae9_, ae7, ae5 = (ae9.MODELS[k] for k in ("ae9", "ae7", "ae5"))
        self.assertEqual([m.has("lighting") for m in (ae9_, ae7, ae5)], [False, False, False])
        self.assertEqual([m.has("encoder") for m in (ae9_, ae7, ae5)], [True, False, True])
        self.assertEqual([m.has("input_select") for m in (ae9_, ae7, ae5)], [False, True, True])
        self.assertTrue(ae9_.has("aux_in") and ae5.has("front_mic") and not ae7.has("front_mic"))
        self.assertEqual([m.features.get("speaker_codes") for m in (ae9_, ae7, ae5)], ["ae9"] * 3)
        self.assertEqual(ae5.features["lighting_option"], "ae5_led")   # kit 0.9.0
        self.assertTrue(ae9.CA0132_MODELS["ae5"].has("lighting"))   # the kernel's driver has it
        self.assertEqual(len(ae7.features["dac_filter_names"]), ae7.features["dac_filters"])
        self.assertEqual(ae7.features["hp_gain_names"][1], "Normal (32 - 149 ohm)")
        self.assertEqual(ae5.features["optical_out_max"], 96000)
        # driver 0.14.2: the AE-7's DSD is opt-in (kit 0.8.1)
        self.assertFalse(ae7.has("dsd"))
        self.assertEqual(ae7.features["dsd_option"], "ae7_dsd")
        self.assertIsNone(ae9_.features.get("dsd_option"))
        # the AE-7 by driver 0.14: no DSD or encoder; Speaker Setup, optical out; its own rates
        self.assertFalse(ae7.has("dsd") or ae7.has("encoder"))
        self.assertTrue(ae7.has("speaker_setup") and ae7.features["optical_out_max"] == 96000)
        self.assertTrue(ae9_.has("speaker_setup") and ae9_.has("dsd"))
        self.assertEqual(ae7.features["dsp_rates"], (44100, 48000, 88200, 96000))
        self.assertEqual(ae7.features["mic_rates"], (44100, 48000, 96000))
        self.assertNotIn(176400, ae7.features["direct_rates"])
        self.assertEqual((ae7.features["direct_channels"], ae7.features["formats"]), (2, ("S32_LE",)))
        for k in ("dsp_rates", "direct_rates", "direct_channels", "mic_rates", "whu_rates", "formats"):
            self.assertIsNone(ae9_.features[k], k)      # the AE-9 keeps the apps' own logic
        for m in ae9.MODELS.values():    # every model words every feature
            self.assertTrue({"lighting", "encoder", "aux_in", "line_in", "input_select",
                             "front_mic", "optical_out_max", "dac_filters"} <= set(m.features))

    def test_pipewire_nodes_of_our_cards(self):
        ae7 = {"node.name": "alsa_output.pci-0000_07_00.0.analog-stereo", "alsa.id": "AE7",
               "alsa.driver_name": "snd_hda_codec_creative_ae9", "api.alsa.path": "hw:AE7,0", "alsa.card": 0}
        self.assertTrue(ae9.is_our_card(ae7) and ae9.is_ae9(ae7))
        self.tree(self.t.AE7_CARD, self.t.AE9_CARD)
        ae7c, ae9c = ae9.find_cards()
        self.assertTrue(ae9.is_our_card(ae7, ae7c))
        self.assertFalse(ae9.is_our_card(ae7, ae9c))
        self.assertTrue(ae9.is_our_card(SINK | {"alsa.id": "AE9"}, ae9c))
        dropin = {"node.name": "alsa_input.ae7_optical", "api.alsa.path": "hw:AE7,1"}
        self.assertTrue(ae9.is_our_card(dropin, ae7c))
        self.assertEqual(ae9.input_kind({"node.name": "x", "api.alsa.path": "hw:AE7,2"}), "what_u_hear")
        self.assertEqual(ae9.output_kind({"node.name": "x", "api.alsa.path": "hw:AE7,4"}), "optical_out")
        self.assertEqual(ae9.output_kind({"node.name": "x", "api.alsa.path": "hw:HDMI,4"}), "main")
        # PipeWire's paths are numeric (hw:2,4): they count only with our driver
        ours = {"node.name": "x", "api.alsa.path": "hw:2,4", "alsa.driver_name": "snd_hda_codec_creative_ae9"}
        self.assertEqual(ae9.output_kind(ours), "optical_out")
        self.assertEqual(ae9.output_kind(ours | {"alsa.driver_name": "snd_hda_intel"}), "main")
        self.assertEqual(ae9.input_kind(ours | {"api.alsa.path": "hw:2,1"}), "optical_in")
        self.assertEqual((ae7c.index, ae9c.index), (0, 1))
        self.assertTrue(ae9.is_our_card(ours | {"api.alsa.path": "hw:1,4"}, ae9c))
        self.assertFalse(ae9.is_our_card(ours | {"api.alsa.path": "hw:1,4"}, ae7c))
        self.assertFalse(ae9.is_our_card(ours, ae9c))          # hw:2: neither card
        # cards renumbered (a driver reload): the AE-7 is card 1 now, the
        # AE-9 Card still says 1. The node's alsa.id names the AE-7, and wins.
        moved = ae7 | {"api.alsa.path": "hw:1,0", "alsa.card": 1}
        self.assertFalse(ae9.is_our_card(moved, ae9c))
        self.assertTrue(ae9.is_our_card(moved, ae7c))
        self.assertFalse(ae9.is_our_card(dropin | {"alsa.id": "AE9"}, ae7c))   # alsa.id beats the name

    def test_the_fake_linker_stops(self):
        from sbae9kit.testing.pipewire import FakeLinker
        self.assertIsNone(FakeLinker(None).stop())


class VendorTest(unittest.TestCase):
    def test_sync_wants_an_app_folder_that_exists(self):
        import subprocess
        gone = os.path.join(tempfile.gettempdir(), "sbae9kit-no-such-app", "SbAe9-Typo")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "sync_kit.py"), "--allow-dirty", gone],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("no such app folder", r.stderr)
        self.assertFalse(os.path.exists(gone))

    def test_sync_and_verify(self):
        import subprocess
        app = tempfile.mkdtemp()
        try:
            # --allow-dirty: this test runs on a working tree, edits and all
            r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "sync_kit.py"), "--allow-dirty", app],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            kit = os.path.join(app, "sbae9kit")
            self.assertEqual(vendor.verify(kit, allow_dirty=True), [])
            with open(os.path.join(kit, "glass.py"), "a") as f:
                f.write("# local tweak\n")
            self.assertTrue(any("glass.py" in p for p in vendor.verify(kit, allow_dirty=True)))
        finally:
            shutil.rmtree(app)

    def test_sub_folders_and_data_files_come_along(self):
        import subprocess
        sub = os.path.join(ROOT, "sbae9kit", "_probe")
        app = tempfile.mkdtemp()
        os.makedirs(os.path.join(sub, "fixtures"))
        try:
            for rel, text in (("__init__.py", ""), ("fixtures/x.json", "{}")):
                with open(os.path.join(sub, rel), "w") as f:
                    f.write(text)
            sync = [sys.executable, os.path.join(ROOT, "tools", "sync_kit.py")]
            # files git doesn't track are refused, and the app is left alone
            r = subprocess.run(sync + [app], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("not in git: sbae9kit/_probe/__init__.py", r.stderr)
            self.assertFalse(os.path.exists(os.path.join(app, "sbae9kit")))
            r = subprocess.run(sync + ["--allow-dirty", app], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            kit = os.path.join(app, "sbae9kit")
            self.assertTrue(os.path.exists(os.path.join(kit, "_probe", "fixtures", "x.json")))
            self.assertIn("_probe/fixtures/x.json", vendor.read_manifest(kit))
            # untracked kit files make it a draft copy, which verify() rejects
            self.assertTrue(vendor.read_manifest(kit)["commit"].endswith("-dirty"))
            with mock.patch.dict(os.environ, {vendor.ALLOW_DIRTY_ENV: ""}):
                self.assertTrue(vendor.verify(kit)[0].startswith("draft copy:"))
            self.assertEqual(vendor.verify(kit, allow_dirty=True), [])
            os.remove(os.path.join(kit, "_probe", "fixtures", "x.json"))
            self.assertTrue(any("missing" in p for p in vendor.verify(kit, allow_dirty=True)))
        finally:
            shutil.rmtree(sub)
            shutil.rmtree(app)

    def _copy(self, commit):
        """A synced copy whose MANIFEST names `commit`."""
        import subprocess
        app = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, app)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "sync_kit.py"), "--allow-dirty", app],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        kit = os.path.join(app, "sbae9kit")
        path = os.path.join(kit, "MANIFEST")
        with open(path) as f:
            lines = [f"commit {commit}\n" if line.startswith("commit ") else line for line in f]
        with open(path, "w") as f:
            f.writelines(lines)
        return kit

    def test_a_draft_copy_fails_unless_allowed(self):
        kit = self._copy("b86eb6f-dirty")
        with mock.patch.dict(os.environ, {vendor.ALLOW_DIRTY_ENV: ""}):
            self.assertEqual(vendor.verify(kit), ["draft copy: synced from uncommitted kit files "
                                                  "(commit b86eb6f-dirty); sync a committed kit"])
            self.assertEqual(vendor.verify(kit, allow_dirty=True), [])
        with mock.patch.dict(os.environ, {vendor.ALLOW_DIRTY_ENV: "1"}):
            self.assertEqual(vendor.verify(kit), [])
            self.assertEqual(len(vendor.verify(kit, allow_dirty=False)), 1)
        with mock.patch.dict(os.environ, {vendor.ALLOW_DIRTY_ENV: ""}):
            self.assertEqual(vendor.verify(self._copy("b86eb6f")), [])

    def test_a_stray_compiled_file_fails(self):
        kit = self._copy("b86eb6f")
        cache = os.path.join(kit, "__pycache__")
        os.makedirs(cache, exist_ok=True)
        for path in (os.path.join(cache, "glass.cpython-314.pyc"), os.path.join(kit, "testing", "__pycache__", "x.pyc")):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "wb").close()
        self.assertEqual(vendor.verify(kit, allow_dirty=False), [])
        for rel in ("evil.pyc", "testing/old.pyo"):
            open(os.path.join(kit, *rel.split("/")), "wb").close()
        self.assertEqual(vendor.verify(kit, allow_dirty=False),
                         [f"{rel}: compiled file outside __pycache__ (not part of the kit); delete it"
                          for rel in ("evil.pyc", "testing/old.pyo")])


class OddInput(unittest.TestCase):

    def test_version_strings(self):
        for v, want in (("0.14.1-kit17", (0, 14, 1)), ("0.14.0-zxr", (0, 14, 0)), ("v0.14.1", (0, 14, 1)),
                        ("0.14.1+git5", (0, 14, 1)), ("0.14.1~rc1", (0, 14, 1)), ("0.14", (0, 14, 0)),
                        ("0.6.8", (0, 6, 8)), ("", ()), (None, ()), ("unknown", ())):
            with self.subTest(v=v):
                self.assertEqual(ae9.version_tuple(v), want)
        self.assertTrue(ae9.driver_at_least(0, 14, 0, version="0.14"))
        self.assertFalse(ae9.driver_at_least(0, 14, 1, version="0.14.0-zxr"))
        self.assertFalse(ae9.driver_at_least(0, 1, 0, version="unknown"))

    def test_a_name_cut_mid_character_reads(self):
        from sbae9kit import boards
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "cards")
            with open(path, "wb") as f:
                f.write(b" 1 [Cafe           ]: USB-Audio - Caf\xe4\xb8\n")
            for read in (boards._read, ae9._read):
                with self.subTest(read=read.__module__):
                    self.assertEqual(read(path), "1 [Cafe           ]: USB-Audio - Caf\ufffd")


if __name__ == "__main__":
    unittest.main()
