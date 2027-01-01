# SPDX-License-Identifier: GPL-2.0-only
"""sbae9kit.testing.mixer: the fake AE-9 ALSA mixer."""

import errno
import os
import select
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sbae9kit import mixer as alsa  # noqa: E402
from sbae9kit.testing.mixer import ANSWERING, LIVE_CONTROLS, FakeMixer, load_controls  # noqa: E402


class FakeMixerTest(unittest.TestCase):
    def setUp(self):
        self.m = FakeMixer(0)    # the whole card, the default from kit 0.6.0

    def tearDown(self):
        self.m.close()

    def test_iec958_status(self):
        m = self.m
        c = m.add_iec958(status=b"\x06")
        self.assertEqual(c.type, alsa.TYPE_IEC958)
        self.assertEqual(m.get_iec958("IEC958 Playback Default")[:2], b"\x06\x00")
        m.read_events()
        m.set_iec958("IEC958 Playback Default", b"\x04")
        self.assertEqual(m.get_iec958("IEC958 Playback Default")[0], 0x04)
        self.assertEqual(len(m.get_iec958("IEC958 Playback Default")), 24)
        self.assertEqual(m.read_events(), [(c.numid, alsa.EVENT_MASK_VALUE)])

    def test_starts_from_the_real_snapshot(self):
        self.assertEqual(len(self.m.by_numid), len(load_controls(LIVE_CONTROLS)))
        self.assertTrue(self.m.has("Direct Mode Switch"))
        self.assertIs(FakeMixer.last, self.m)
        # the driver's controls, as the real card has them (testing.DRIVER_VERSION)
        for name in ("Card Model", "Card Answering", "Driver Health", "Optical Out Playback Switch",
                     "IEC958 Playback Default", "Mic Gain Capture Volume", "Headphone Profile",
                     "Head Unit 3.5mm Phones Plugged", "DAC Filter"):
            self.assertTrue(self.m.has(name), name)
        self.assertFalse(self.m.has("XLR Gain Capture Volume"))       # renamed after 0.9.2
        self.assertFalse(self.m.controls["Card Answering"].writable)
        # the snapshot's own state follows the driver's rule, whichever mode it was taken in
        self.assertEqual(self.m.controls["SBX Switch"].inactive, bool(self.m.get("Direct Mode Switch")))
        self.assertEqual(len(self.m.get_iec958("IEC958 Playback Con Mask")), 24)
        old = FakeMixer(0, live=False)
        self.addCleanup(old.close)
        self.assertTrue(old.has("XLR Gain Capture Volume"))
        self.assertEqual(len(old.controls), 36)

    def test_driver_rules_direct_mode_and_sbx(self):
        m = FakeMixer(0, greys=True)     # the drivers before 0.15.3 (kit 0.10.0)
        self.addCleanup(m.close)
        m.external("Scout Mode Switch", False)
        m.direct_mode(sbx=False)                                       # whatever the snapshot had
        self.assertTrue(m.get("Direct Mode Switch") and m.controls["SBX Switch"].inactive)
        self.assertEqual(m.get("IEC958 Playback Default"), 4)          # the real get()'s int view
        self.assertEqual(m.get("IEC958 Playback Con Mask"), 6)
        sbx = m.controls["SBX Switch"]
        m.read_events()
        m.set("SBX Switch", not m.get("SBX Switch"))                   # locked with Direct Mode on
        self.assertFalse(m.get("SBX Switch"))
        self.assertEqual(m.read_events(), [(sbx.numid, alsa.EVENT_MASK_VALUE)])
        m.dsp_mode()                                                   # Direct Mode off
        self.assertFalse(sbx.inactive)
        self.assertFalse(m.controls["Speaker Config"].inactive)
        self.assertFalse(m.controls["Headphone Profile"].inactive)
        self.assertTrue(m.controls["FX Crystalizer Switch"].inactive)  # needs SBX on too
        self.assertFalse(m.controls["EQ Preset"].inactive)             # the EQ alone (0.14.0 on)
        self.assertFalse(m.controls["EQ 1kHz Volume"].inactive)
        m.external("Scout Mode Switch", True)                          # ... but not with Scout Mode
        self.assertTrue(m.controls["EQ Switch"].inactive)
        m.external("Scout Mode Switch", False)
        m.read_events()
        m.set("SBX Switch", True)
        self.assertFalse(m.controls["FX Crystalizer Switch"].inactive)
        self.assertFalse(m.controls["Scout Mode Switch"].inactive)
        ev = m.read_events()
        self.assertEqual(ev[0], (sbx.numid, alsa.EVENT_MASK_VALUE))
        self.assertIn((m.controls["FX Crystalizer Switch"].numid, alsa.EVENT_MASK_INFO), ev)
        m.external("Scout Mode Switch", True)                          # SBX on: the EQ stays
        self.assertFalse(m.controls["EQ Switch"].inactive)
        self.assertFalse(m.controls["Direct Mode Switch"].inactive)
        m.external("Direct Mode Switch", True)                         # back: all greyed again
        self.assertTrue(all(m.controls[n].inactive for n in m.controls
                            if n.startswith(("FX ", "EQ ", "Speaker ")) or n == "SBX Switch"))
        self.assertTrue(m.get("SBX Switch"))                           # keeps its value
        before = FakeMixer(0, live=True, eq_alone=False, greys=True)   # driver 0.13: EQ needs SBX
        self.addCleanup(before.close)
        before.external("Scout Mode Switch", False)
        before.direct_mode(sbx=False)
        before.dsp_mode()
        self.assertTrue(before.controls["EQ Preset"].inactive)
        before.set("SBX Switch", True)
        self.assertFalse(before.controls["EQ Preset"].inactive)
        old = FakeMixer(0, live=False)        # 0.6.8: no rule
        self.addCleanup(old.close)
        old.set("SBX Switch", True)
        self.assertTrue(old.get("SBX Switch"))
        self.assertFalse(old.controls["FX Bass Switch"].inactive)

    def test_adding_a_control_it_has_replaces_it(self):
        c = self.m.controls["Optical Out Playback Switch"]
        n = (len(self.m.controls), len(self.m.by_numid))
        d = self.m.add_bool("Optical Out Playback Switch", True, writable=False)
        self.assertEqual((d.numid, (len(self.m.controls), len(self.m.by_numid))), (c.numid, n))
        self.assertIs(self.m.by_numid[c.numid], d)
        self.assertTrue(self.m.get("Optical Out Playback Switch"))

    def test_writes_are_logged_and_come_back_as_events(self):
        self.m.set("Head Unit Output", "Headphones")
        self.assertEqual(self.m.get("Head Unit Output"), 1)
        self.assertEqual(self.m.writes, [("Head Unit Output", 1)])
        ev = self.m.read_events()
        self.assertEqual(ev, [(self.m.controls["Head Unit Output"].numid, alsa.EVENT_MASK_VALUE)])
        self.assertEqual(self.m.read_events(), [])

    def test_outside_changes_are_events_but_not_writes(self):
        self.m.external("Master Playback Volume", 120)
        self.assertEqual(self.m.writes, [])
        self.assertEqual(len(self.m.read_events()), 1)

    def test_inactive_controls_keep_their_value_and_send_info(self):
        self.m.set_inactive("FX Bass Switch")
        c = self.m.refresh_info(self.m.controls["FX Bass Switch"].numid)
        self.assertTrue(c.inactive)
        self.m.set("FX Bass Switch", True)             # still writable, kept for later, like the card
        self.assertTrue(self.m.get("FX Bass Switch"))
        masks = [mask for _, mask in self.m.read_events()]
        self.assertEqual(masks, [alsa.EVENT_MASK_INFO, alsa.EVENT_MASK_VALUE])

    def test_controls_newer_drivers_add(self):
        self.m.add_bool("Optical Out Playback Switch", True)
        self.m.add_bool("Head Unit 3.5mm Phones Plugged", False, writable=False)
        self.m.add_enum("Capture Bit Depth", ["24-bit", "32-bit"])
        self.assertFalse(self.m.controls["Head Unit 3.5mm Phones Plugged"].writable)
        self.m.set("Capture Bit Depth", "32-bit")
        self.assertEqual(self.m.get("Capture Bit Depth"), 1)
        self.m.remove("Optical Out Playback Switch")
        self.assertFalse(self.m.has("Optical Out Playback Switch"))


class EnumRefusal(unittest.TestCase):
    """Driver 0.14.2: every enum refuses an item past its list (kit 0.8.1)."""

    def test_past_the_items_is_einval(self):
        f = FakeMixer()
        for name in ("EQ Preset", "Speaker Config", "Headphone Profile", "FX Smart Volume Mode",
                     "DAC Filter"):
            before = f.get(name)
            n = len(f.controls[name].items)
            with self.assertRaises(alsa.AlsaError) as e:
                f.set(name, n)
            self.assertEqual(e.exception.errno, errno.EINVAL)
            self.assertEqual(f.get(name), before)            # nothing changed
            self.assertEqual(f.writes[-1], (name, n))        # the write was tried
        with self.assertRaises(alsa.AlsaError):
            f.set("EQ Preset", -1)
        f.set("EQ Preset", len(f.controls["EQ Preset"].items) - 1)   # the last one is fine

    def test_a_name_not_in_the_list(self):
        with self.assertRaises(ValueError):
            FakeMixer().set("Speaker Config", "7.1")


class FakeEvents(unittest.TestCase):

    def test_unread_events_never_block(self):
        f = FakeMixer(0, live=True)
        for i in range(70000):            # more than a 64 KiB pipe holds
            f._event(1, alsa.EVENT_MASK_VALUE)
        self.assertEqual(len(f.read_events()), 70000)
        self.assertEqual(f.read_events(), [])


class LosingTheCard(unittest.TestCase):
    MASTER = "Master Playback Switch"

    def test_lose_card(self):
        m = FakeMixer(live=True)
        fd = m.subscribe()
        m.set(self.MASTER, False)
        m.lose_card()
        self.assertTrue(m.lost)
        self.assertFalse(m.card_back)
        self.assertEqual(m.read_events(), [(m.controls[self.MASTER].numid, alsa.EVENT_MASK_VALUE)])
        # still readable, so a watcher on the fd runs again and gets the CardLost
        self.assertEqual(select.select([fd], [], [], 0)[0], [fd])
        with self.assertRaises(alsa.CardLost) as e:
            m.read_events()
        self.assertEqual(e.exception.errno, errno.ENODEV)
        with self.assertRaises(OSError):
            os.fstat(fd)   # let go, as the real mixer does
        for call in (lambda: m.get(self.MASTER), lambda: m.set(self.MASTER, True), m.rescan,
                     m.read_events, lambda: m.get_iec958("IEC958 Playback Default"),
                     lambda: m.refresh_info(1), m.subscribe):
            with self.assertRaises(alsa.CardLost):
                call()
        self.assertTrue(m.has(self.MASTER))
        self.assertEqual(m.writes, [(self.MASTER, False)])
        m.close()

    def test_reload_card(self):
        m = FakeMixer(live=True)
        m.reload_card()
        self.assertTrue(m.lost and m.card_back)
        with self.assertRaises(alsa.CardLost):
            m.get(self.MASTER)
        self.assertFalse(FakeMixer(live=True).lost)   # the reloaded card

    def test_stop_answering(self):
        m = FakeMixer(live=True)
        m.read_events()
        m.stop_answering()
        self.assertFalse(m.get(ANSWERING))
        self.assertEqual(m.read_events(), [(m.controls[ANSWERING].numid, alsa.EVENT_MASK_VALUE)])
        for call in (lambda: m.set(self.MASTER, True), lambda: m.set_iec958("IEC958 Playback Default", b"\x04")):
            with self.assertRaises(alsa.AlsaError) as e:
                call()
            self.assertNotIsInstance(e.exception, alsa.CardLost)
            self.assertEqual(e.exception.errno, errno.ENODEV)
        self.assertFalse(m.lost)
        m.get(self.MASTER)   # reads still work
        self.assertEqual(m.writes, [])
        m.stop_answering(False)
        self.assertTrue(m.get(ANSWERING))
        m.set(self.MASTER, True)
        # a card without the control
        old = FakeMixer(live=False)
        old.stop_answering()
        self.assertFalse(old.has(ANSWERING))
        with self.assertRaises(alsa.AlsaError):
            old.set(self.MASTER, True)


class Closed(unittest.TestCase):
    """A closed FakeMixer refuses calls as the real one does (kit 0.7.0)."""

    def test_closed_refuses(self):
        m = FakeMixer()
        m.close()
        m.close()                                 # twice is fine
        for call in (lambda: m.get("SBX Switch"), lambda: m.set("SBX Switch", True),
                     lambda: m.get_iec958("IEC958 Playback Default"),
                     lambda: m.set_iec958("IEC958 Playback Default", b"\x04"),
                     m.subscribe, m.read_events, m.rescan, lambda: m.refresh_info(1)):
            with self.assertRaises(alsa.AlsaError) as e:
                call()
            self.assertNotIsInstance(e.exception, alsa.CardLost)
            self.assertEqual(e.exception.errno, errno.ENODEV)
        self.assertTrue(m.has("SBX Switch"))
        self.assertEqual(len(m.named("Playback Channel Map")), 2)

    def test_lost_then_closed_is_card_lost(self):
        m = FakeMixer()
        m.lose_card()
        with self.assertRaises(alsa.CardLost):
            m.read_events()                       # closes, as the real one lets go
        self.assertTrue(m.closed)
        with self.assertRaises(alsa.CardLost):
            m.get("SBX Switch")


class SameNames(unittest.TestCase):
    CM = "Playback Channel Map"

    def test_the_live_card_has_both_channel_maps(self):
        m = FakeMixer(live=True)
        self.assertEqual(len(m.by_numid), 76)   # the card on 0.14.2: 76 controls, 75 names
        self.assertEqual(len(m.controls), 75)
        self.assertEqual([(c.device, c.count) for c in sorted(m.named(self.CM), key=lambda c: c.device)],
                         [(0, 6), (4, 2)])
        self.assertEqual(m.controls[self.CM].device, 0)   # a bare name means device 0, as in ALSA
        self.assertEqual(m.get(self.CM), 0)   # idle on 0.14.2 (test_each_keeps_its_own_value tells them apart)
        dev4 = next(c for c in m.named(self.CM) if c.device == 4)
        self.assertEqual(m.get(dev4), 0)
        self.assertEqual(m.get(dev4.numid), 0)
        self.assertTrue(m.has(dev4.numid) and m.has(dev4) and m.has(self.CM))
        self.assertFalse(m.has(999) or m.has("Nothing"))

    def test_each_keeps_its_own_value(self):
        spec = [{"name": self.CM, "type": alsa.TYPE_INTEGER, "count": 2, "min": 0, "max": 36,
                 "items": [], "value": v, "iface": alsa.IFACE_PCM, "device": d}
                for v, d in ((7, 4), (3, 0))]
        m = FakeMixer(spec=spec)
        dev4, dev0 = m.by_numid[1], m.by_numid[2]
        self.assertIs(m.controls[self.CM], dev0)
        m.set(dev4, 9)
        self.assertEqual((m.get(dev4), m.get(self.CM)), (9, 3))
        m.set(self.CM, 5)
        self.assertEqual((m.get(dev4.numid), m.get(dev0)), (9, 5))
        self.assertEqual(m.read_events(), [(1, alsa.EVENT_MASK_VALUE), (2, alsa.EVENT_MASK_VALUE)])
        self.assertEqual(m.writes, [(self.CM, 9), (self.CM, 5)])


if __name__ == "__main__":
    unittest.main()
