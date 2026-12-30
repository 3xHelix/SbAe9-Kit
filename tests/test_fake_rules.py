# SPDX-License-Identifier: GPL-2.0-only
"""The fake card's write rules as the released driver 0.15.1 has them (kit
0.9.1): EQ Preset and Scout Mode change other controls, read-only controls
refuse, a write that changes nothing sends no event, Headphone
Virtualization stays on where the board can't turn it off, and plugs."""

import errno
import unittest

from sbae9kit import mixer as alsa
from sbae9kit.testing import ae5
from sbae9kit.testing import mixer as fm
from sbae9kit.testing.mixer import FakeMixer


def eq(m):
    return [m.get(n) for n in fm.EQ_VALUES]


def value_events(m):
    return [n for n, mask in m.read_events() if mask & alsa.EVENT_MASK_VALUE]


class Preset(unittest.TestCase):

    def setUp(self):
        self.m = FakeMixer()
        self.m.dsp_mode(sbx=True)
        self.m.read_events()

    def test_rounding_as_the_driver(self):
        self.assertEqual([fm.eq_step(t) for t in (0, 5, 4, -5, -4, -25, 30, 68, -50)],
                         [12, 13, 12, 11, 12, 9, 15, 19, 7])

    def test_preset_sets_the_bands(self):
        self.m.set(fm.EQ_PRESET, "Rock")
        self.assertEqual(eq(self.m), [12, 12, 12, 14, 13, 12, 15, 13, 11, 15, 15])
        self.m.set(fm.EQ_PRESET, "Pop")          # pre-gain -1 dB, 0.1 dB values rounded
        self.assertEqual(eq(self.m), [11, 14, 15, 14, 15, 13, 15, 13, 18, 18, 17])
        self.m.set(fm.EQ_PRESET, "Flat")
        self.assertEqual(eq(self.m), [12] * 11)

    def test_every_preset_has_a_curve(self):
        items = self.m.controls[fm.EQ_PRESET].items
        self.assertEqual(sorted(items), sorted(fm.EQ_PRESETS))
        for curve in fm.EQ_PRESETS.values():
            self.assertEqual(len(curve), len(fm.EQ_VALUES))

    def test_preset_tells_every_other_dsp_control(self):
        self.m.set(fm.EQ_PRESET, "Rock")
        numids = value_events(self.m)
        band = self.m.controls["EQ 125Hz Volume"].numid
        self.assertIn(self.m.controls[fm.EQ_PRESET].numid, numids)
        self.assertIn(band, numids)
        self.assertIn(self.m.controls["FX Surround Switch"].numid, numids)
        self.assertNotIn(self.m.controls["Master Playback Volume"].numid, numids)

    def test_same_preset_again_is_still_a_change(self):
        self.m.set(fm.EQ_PRESET, "Rock")
        self.m.read_events()
        self.m.set("EQ 125Hz Volume", 20)
        self.m.set(fm.EQ_PRESET, "Rock")          # the bands go back to Rock's
        self.assertEqual(self.m.get("EQ 125Hz Volume"), 14)
        self.assertTrue(value_events(self.m))

    def test_old_item_names_leave_the_bands(self):
        self.m.set_items(fm.EQ_PRESET, ["Off", "Custom"])
        self.m.set("EQ 1kHz Volume", 20)
        self.m.set(fm.EQ_PRESET, 1)
        self.assertEqual(self.m.get("EQ 1kHz Volume"), 20)

    def test_without_driver_rules_nothing_moves(self):
        m = FakeMixer(live=False)                 # driver 0.6.8: no rules
        before = [m.get(n) for n in fm.EQ_VALUES if m.has(n)]
        m.set(fm.EQ_PRESET, 1)
        self.assertEqual([m.get(n) for n in fm.EQ_VALUES if m.has(n)], before)


class Scout(unittest.TestCase):

    def setUp(self):
        self.m = FakeMixer()
        self.m.dsp_mode(sbx=True)
        for n, v in (("FX Smart Volume Switch", False), ("FX Smart Volume Volume", 40),
                     ("FX Smart Volume Mode", 2), (fm.EQ_SWITCH, False)):
            self.m.set(n, v)
        self.m.set(fm.EQ_PRESET, "Jazz")
        self.jazz = eq(self.m)
        self.m.read_events()

    def test_on_sets_smart_volume_and_its_eq(self):
        self.m.set(fm.SCOUT, True)
        self.assertEqual([self.m.get(n) for n in fm.SMART_VOLUME], [True, 90, 0])
        self.assertTrue(self.m.get(fm.EQ_SWITCH))
        self.assertEqual(eq(self.m), [fm.eq_step(t) for t in fm.EQ_SCOUT])
        self.assertIn(self.m.controls["EQ 31Hz Volume"].numid, value_events(self.m))

    def test_off_puts_them_back(self):
        self.m.set(fm.SCOUT, True)
        self.m.set("EQ 1kHz Volume", 3)           # made under Scout Mode: dropped
        self.m.set(fm.SCOUT, False)
        self.assertEqual([self.m.get(n) for n in fm.SMART_VOLUME], [False, 40, 2])
        self.assertFalse(self.m.get(fm.EQ_SWITCH))
        self.assertEqual(eq(self.m), self.jazz)

    def test_same_value_is_no_change(self):
        self.m.set(fm.SCOUT, False)
        self.assertEqual(self.m.read_events(), [])
        self.assertEqual(eq(self.m), self.jazz)

    def test_the_ae5_has_it_too(self):
        m = ae5.FakeAe5Mixer()
        m.dsp_mode(sbx=True)
        m.set(fm.SCOUT, True)
        self.assertEqual(m.get("FX Smart Volume Volume"), 90)


class Writes(unittest.TestCase):

    def test_read_only_refuses(self):
        m = FakeMixer()
        with self.assertRaises(alsa.AlsaError) as cm:
            m.set(fm.HU_PHONES, True)
        self.assertEqual(cm.exception.errno, errno.EPERM)
        self.assertFalse(m.get(fm.HU_PHONES))
        self.assertNotIn((fm.HU_PHONES, True), m.writes)
        m.external(fm.HU_PHONES, True)            # the card itself can
        self.assertTrue(m.get(fm.HU_PHONES))

    def test_no_change_no_event(self):
        m = FakeMixer()
        m.read_events()
        m.set("Master Playback Volume", m.get("Master Playback Volume"))
        self.assertEqual(m.read_events(), [])
        self.assertEqual(m.writes[-1][0], "Master Playback Volume")   # still logged
        m.set("Master Playback Volume", 3)
        self.assertEqual(value_events(m), [m.controls["Master Playback Volume"].numid])
        m.external("Master Playback Volume", 3)
        self.assertEqual(m.read_events(), [])

    def test_bytes_no_change_no_event(self):
        m = ae5.FakeAe5Mixer(led=True)
        m.read_events()
        m.set_bytes("AE-5 On-Card LEDs", bytes(3))
        self.assertEqual(m.read_events(), [])
        m.set_bytes("AE-5 On-Card LEDs", b"\x01")
        self.assertTrue(m.read_events())


class HeadphoneVirtualization(unittest.TestCase):

    def test_the_ae9_turns_it_off(self):
        m = FakeMixer()
        m.set(fm.HP_VIRT, True)
        m.set(fm.HP_VIRT, False)
        self.assertFalse(m.get(fm.HP_VIRT))

    def test_the_ae5_snaps_back(self):
        m = ae5.FakeAe5Mixer()
        m.read_events()
        m.set(fm.HP_VIRT, False)
        self.assertTrue(m.get(fm.HP_VIRT))
        self.assertEqual(value_events(m), [m.controls[fm.HP_VIRT].numid])
        self.assertEqual(m.writes[-1], (fm.HP_VIRT, False))


class Plug(unittest.TestCase):

    def test_auto_switch(self):
        m = FakeMixer()
        m.set(fm.HU_AUTO, True)
        m.set(fm.HU_OUTPUT, "Speakers")
        m.read_events()
        m.plug()
        self.assertTrue(m.get(fm.HU_PHONES))
        self.assertEqual(m.get(fm.HU_OUTPUT), 1)
        self.assertEqual(value_events(m), [m.controls[fm.HU_PHONES].numid,
                                           m.controls[fm.HU_OUTPUT].numid])
        m.plug(plugged=False)
        self.assertEqual(m.get(fm.HU_OUTPUT), 0)

    def test_auto_switch_off_only_plugs(self):
        m = FakeMixer()
        m.set(fm.HU_AUTO, False)
        m.set(fm.HU_OUTPUT, "Speakers")
        m.plug()
        self.assertEqual(m.get(fm.HU_OUTPUT), 0)

    def test_other_jacks(self):
        m = ae5.FakeAe5Mixer()
        m.plug("Front Panel Headphone Plugged")
        self.assertTrue(m.get("Front Panel Headphone Plugged"))
        m.read_events()
        m.plug("Front Panel Headphone Plugged")   # already in: nothing
        self.assertEqual(m.read_events(), [])


if __name__ == "__main__":
    unittest.main()
