# SPDX-License-Identifier: GPL-2.0-only
"""The open PCM's format and native DSD (ae9.pcm_stream / pcm_format /
dsd_info, kit 0.9.1), and the fake PipeWire's restart and node params."""

import shutil
import tempfile
import unittest

from sbae9kit import ae9, boards, testing
from sbae9kit.testing import ae5
from sbae9kit.testing.pipewire import FakePipeWire, SINK, LIVE_WHAT_U_HEAR


class Streams(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="kit-streams-")
        self.addCleanup(shutil.rmtree, self.root, True)
        old = boards.ROOT
        self.addCleanup(lambda: (setattr(boards, "ROOT", old), boards.refresh()))
        testing.fake_sound_tree(self.root)

    def test_closed(self):
        self.assertIsNone(ae9.pcm_stream())
        testing.fake_hw_params(self.root, fmt=None)
        self.assertIsNone(ae9.pcm_stream())
        self.assertIsNone(ae9.pcm_format())
        self.assertIsNone(ae9.dsd_info(ae9.pcm_stream()))

    def test_pcm(self):
        testing.fake_hw_params(self.root, rate=192000)
        f = ae9.pcm_stream()
        self.assertEqual((f["format"], f["rate"], f["channels"], f["period_size"]),
                         ("S32_LE", "192000", "2", "1024"))
        self.assertEqual(ae9.pcm_format(), "S32_LE")
        self.assertEqual(ae9.pcm_open_at(), (192000, 2))
        self.assertIsNone(ae9.dsd_info(f))

    def test_dsd(self):
        testing.fake_hw_params(self.root, fmt="DSD_U32_BE", rate=88200)
        d = ae9.dsd_info(ae9.pcm_stream())
        self.assertEqual(d, {"format": "DSD_U32_BE", "rate": 88200, "channels": 2,
                             "bit_clock": ae9.DSD64_HZ, "name": "DSD64"})
        self.assertEqual(ae9.dsd_info({"format": "DSD_U32_BE", "rate": "176400"})["name"], "DSD128")
        self.assertEqual(ae9.dsd_info({"format": "DSD_U8", "rate": "352800"})["name"], "DSD64")
        self.assertEqual(ae9.dsd_info({"format": "DSD_U32_BE", "rate": "48000"})["name"], "DSD")
        self.assertIsNone(ae9.dsd_info({"format": "DSD_U32_BE"}))

    def test_other_pcms_and_cards(self):
        testing.fake_hw_params(self.root, pcm="pcm2c", rate=48000, channels=6)
        self.assertEqual(ae9.pcm_open_at("pcm2c"), (48000, 6))
        testing.fake_hw_params(self.root, card_id="AE5", pcm="pcm4p", fmt="S16_LE", rate=96000)
        self.assertEqual(ae9.pcm_format("pcm4p", card_id="AE5"), "S16_LE")


class PipeWireRestart(unittest.TestCase):

    def test_new_ids_streams_back_captures_gone(self):
        pw = FakePipeWire()
        sink = pw.node(SINK)["id"]
        pw.add_stream("Firefox", "video")
        cap = pw.capture_node("meter", "Meter", ("FL", "FR"))
        objs = pw.add_card_objects(ae5.pw_objects(index=3, pci="0000_07_00.0"))
        before = set(pw.objects)
        version = pw.version
        pw.restart()
        self.assertEqual(pw.restarts, 1)
        self.assertGreater(pw.version, version)
        self.assertFalse(before & set(pw.objects), "PipeWire never reuses ids")
        self.assertNotEqual(pw.node(SINK)["id"], sink)
        self.assertIsNotNone(pw.node(LIVE_WHAT_U_HEAR))
        self.assertNotIn(cap, pw.objects)
        self.assertEqual([pw.props(n)["application.name"] for n in pw.streams], ["Firefox"])
        self.assertTrue(pw.links_from("firefox"))       # reconnected to the sink
        for name in objs:
            self.assertIsNotNone(pw.node(name))

    def test_card_off_stays_off(self):
        pw = FakePipeWire()
        pw.card_present(False)
        pw.restart()
        self.assertIsNone(pw.node(SINK))


class CaptureAfterRestart(unittest.TestCase):     # kit 0.9.2 (AudioMon's idea)

    def capture(self, pw, **kw):
        from sbae9kit.testing.pipewire import make_fake_capture
        return make_fake_capture(pw, {2: ("FL", "FR")}, **kw)("meter", "Meter", 2)

    def test_comes_back_as_a_new_node(self):
        pw = FakePipeWire()
        cap = self.capture(pw)
        old = cap.nid
        pw.restart()
        self.assertNotIn(old, pw.objects)
        cap.take()
        self.assertNotEqual(cap.nid, old)
        self.assertIn(cap.nid, pw.objects)
        self.assertEqual(pw.props(cap.nid)["node.name"], "meter")
        self.assertEqual(cap.reconnects, 1)
        cap.take()
        self.assertEqual(cap.reconnects, 1)          # once per restart

    def test_off_or_stopped_stays_gone(self):
        pw = FakePipeWire()
        cap = self.capture(pw, reconnect=False)
        pw.restart()
        cap.take()
        self.assertNotIn(cap.nid, pw.objects)
        cap = self.capture(pw)
        cap.stop()
        cap.take()
        self.assertNotIn(cap.nid, pw.objects)
        self.assertEqual(cap.reconnects, 0)


class Ae9NodeParams(unittest.TestCase):

    def test_the_snapshots_params_stay(self):
        pw = FakePipeWire()
        params = pw.node(SINK)["info"]["params"]
        self.assertIn("EnumFormat", params)
        self.assertIn("Props", params)


if __name__ == "__main__":
    unittest.main()
