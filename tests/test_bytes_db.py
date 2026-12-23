# SPDX-License-Identifier: GPL-2.0-only
"""Bytes controls and dB scales (kit 0.7.7): mixer.parse_db_tlv, the real
Mixer's get_bytes / set_bytes / db_scale against a stand-in libasound, and
the fakes' (FakeMixer, ca0132, the AE-5 on our driver)."""

import ctypes
import errno
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sbae9kit import mixer as alsa  # noqa: E402
from sbae9kit.testing import ae5, ca0132  # noqa: E402
from sbae9kit.testing.mixer import FakeMixer  # noqa: E402


def _u(v):
    return v & 0xFFFFFFFF


class ParseTlv(unittest.TestCase):

    def test_db_scale(self):
        # Master on a real AE-5 Plus (ca0132): -99 dB, 1 dB steps
        self.assertEqual(alsa.parse_db_tlv([1, 8, _u(-9900), 100], 0, 99), (-99.0, 1.0, False))
        # Capture on our driver: -90 dB, 1 dB, the minimum mutes
        self.assertEqual(alsa.parse_db_tlv([1, 8, _u(-9000), 100 | 0x10000]), (-90.0, 1.0, True))
        self.assertEqual(alsa.parse_db_tlv([1, 8, 2000, 100]).min_db, 20.0)     # Wedge Angle

    def test_minmax(self):
        # a USB DAC's PCM Playback Volume: -128..0 dB over 0..128
        self.assertEqual(alsa.parse_db_tlv([4, 8, _u(-12800), 0], 0, 128), (-128.0, 1.0, False))
        self.assertEqual(alsa.parse_db_tlv([5, 8, _u(-6000), 0], 0, 120), (-60.0, 0.5, True))

    def test_container_and_unknown(self):
        self.assertEqual(alsa.parse_db_tlv([0, 16, 1, 8, _u(-2400), 100]), (-24.0, 1.0, False))
        self.assertIsNone(alsa.parse_db_tlv([3, 16, 0, 1, 1, 8]))     # DB_RANGE: not read
        self.assertIsNone(alsa.parse_db_tlv([2, 8, 0, 0]))            # DB_LINEAR
        self.assertIsNone(alsa.parse_db_tlv([]))
        self.assertIsNone(alsa.parse_db_tlv([0] * 64))                # an empty buffer


class RealMixer(unittest.TestCase):
    """The real Mixer's new calls, with libasound stood in for."""

    def mixer(self, ctype, count, tlv=None, tlv_err=0):
        store = (ctypes.c_ubyte * 512)()
        self.store = store
        self.byte_writes = []
        lib = {
            "snd_ctl_elem_read": lambda h, v: 0,
            "snd_ctl_elem_write": lambda h, v: 0,
            "snd_ctl_elem_value_clear": lambda v: None,
            "snd_ctl_elem_value_set_id": lambda v, i: None,
            "snd_ctl_elem_id_set_numid": lambda i, n: None,
            "snd_ctl_elem_value_get_bytes": lambda v: ctypes.addressof(store),
            "snd_ctl_elem_value_set_byte": lambda v, i, b: self.byte_writes.append((i, b)),
        }

        self.tlv_sizes = []

        def tlv_read(h, id_, buf, size):
            self.tlv_sizes.append(size)
            if tlv_err:
                return tlv_err
            if len(tlv or []) * 4 > size:
                return -errno.ENOMEM            # as the kernel: the buffer is too small
            for i, w in enumerate(tlv or []):
                buf[i] = w
            return 0
        lib["snd_ctl_elem_tlv_read"] = tlv_read
        for k, v in lib.items():
            p = mock.patch.object(alsa, k, v)
            p.start()
            self.addCleanup(p.stop)
        m = alsa.Mixer.__new__(alsa.Mixer)
        c = alsa.Control(numid=1, name="X", type=ctype, count=count, min=0, max=99, items=[],
                         inactive=False, writable=True)
        m.controls, m.by_numid = {"X": c}, {1: c}
        m._h = m._id = m._val = object()
        m.lost, m.card_index = False, 0
        m._lock = mock.MagicMock()
        return m

    def call(self, m, name, *a):
        return getattr(alsa.Mixer, name).__wrapped__(m, *a)

    def test_bytes(self):
        m = self.mixer(alsa.TYPE_BYTES, 6)
        self.store[:3] = [1, 2, 3]
        self.assertEqual(self.call(m, "get_bytes", "X"), bytes([1, 2, 3, 0, 0, 0]))
        self.call(m, "set_bytes", "X", b"\xff\x00\x80")
        self.assertEqual(self.byte_writes, [(0, 255), (1, 0), (2, 128)])
        with self.assertRaises(ValueError):
            self.call(m, "set_bytes", "X", bytes(7))

    def test_bytes_refuse_other_types(self):
        m = self.mixer(alsa.TYPE_INTEGER, 1)
        for name, args in (("get_bytes", ("X",)), ("set_bytes", ("X", b"\x01"))):
            with self.assertRaises(TypeError):
                self.call(m, name, *args)

    def test_db_scale(self):
        m = self.mixer(alsa.TYPE_INTEGER, 1, tlv=[1, 8, _u(-9900), 100])
        self.assertEqual(self.call(m, "db_scale", "X"), (-99.0, 1.0, False))

    def test_long_tlv_gets_a_bigger_buffer(self):   # kit 0.8.3
        tlv = [0, 4 * 72] + [99, 4 * 66] + [0] * 66 + [1, 8, _u(-9900), 100]
        m = self.mixer(alsa.TYPE_INTEGER, 1, tlv=tlv)
        self.assertEqual(self.call(m, "db_scale", "X"), (-99.0, 1.0, False))
        self.assertEqual(self.tlv_sizes, [256, 4096])

    def test_no_tlv_is_none(self):
        m = self.mixer(alsa.TYPE_INTEGER, 1, tlv_err=-6)        # ENXIO: no TLV
        with mock.patch.object(alsa.Mixer, "_card_gone", lambda self: False):
            self.assertIsNone(self.call(m, "db_scale", "X"))


class Fakes(unittest.TestCase):

    def test_led_strip(self):
        f = ca0132.FakeCa0132Mixer("ae5")
        self.assertEqual(f.get_bytes("AE-5 LED Strip"), bytes(300))
        f.set_bytes("AE-5 LED Strip", bytes([255, 0, 0, 0, 255, 0]))   # LED 1 red, LED 2 green
        self.assertEqual(f.get_bytes("AE-5 LED Strip")[:9], bytes([255, 0, 0, 0, 255, 0, 0, 0, 0]))
        self.assertEqual(f.writes[-1], ("AE-5 LED Strip", bytes([255, 0, 0, 0, 255, 0])))
        with self.assertRaises(ValueError):
            f.set_bytes("AE-5 LED Strip", bytes(301))
        with self.assertRaises(TypeError):
            f.set_bytes("AE-5 LED Strip Count", b"\x05")
        with self.assertRaises(TypeError) as e:
            f.set("AE-5 LED Strip", 1)
        self.assertIn("set_bytes()", str(e.exception))

    def test_ca0132_db(self):
        f = ca0132.FakeCa0132Mixer("ae5")
        self.assertEqual(f.db_scale("Master Playback Volume"), (-99.0, 1.0, False))
        self.assertEqual(f.db_scale("Capture Volume"), (-90.0, 1.0, False))
        self.assertEqual(f.db_scale("EQ Band0 Playback Volume"), (-24.0, 1.0, False))
        self.assertIsNone(f.db_scale("Output Select"))
        # 90 is 0 dB, 99 is +9
        s = f.db_scale("Front Playback Volume")
        self.assertEqual(s.min_db + 90 * s.step_db, 0.0)

    def test_ae5_on_our_driver(self):
        f = ae5.FakeAe5Mixer()
        self.assertEqual(f.db_scale("Master Playback Volume"), (-90.0, 0.5, False))
        self.assertEqual(f.db_scale("Capture Volume"), (-90.0, 1.0, True))
        self.assertEqual(f.db_scale("Speaker Level Sub Volume"), (-12.0, 1.0, False))

    def test_ae9_live_card(self):              # kit 0.8.2: from amixer on driver 0.14.2
        f = FakeMixer()
        self.assertEqual(f.db_scale("Master Playback Volume"), (-127.0, 0.5, False))
        self.assertEqual(f.db_scale("Mic Gain Capture Volume"), (0.0, 10.0, False))
        self.assertEqual(f.db_scale("Capture Volume"), (-90.0, 1.0, True))
        self.assertEqual(f.db_scale("EQ 1kHz Volume"), (-12.0, 1.0, False))
        self.assertIsNone(f.db_scale("FX Bass Volume"))   # a percent, no TLV

    def test_no_db_without_a_spec_entry(self):
        spec = [{"name": "Master Playback Volume", "type": alsa.TYPE_INTEGER, "count": 1,
                 "min": 0, "max": 254, "items": [], "value": 0}]
        self.assertIsNone(FakeMixer(spec=spec).db_scale("Master Playback Volume"))

    def test_lost_card(self):
        f = ca0132.FakeCa0132Mixer("ae5")
        f.lose_card()
        for call in (lambda: f.get_bytes("AE-5 LED Strip"), lambda: f.db_scale("Capture Volume"),
                     lambda: f.set_bytes("AE-5 LED Strip", b"\x01")):
            with self.assertRaises(alsa.CardLost):
                call()


if __name__ == "__main__":
    unittest.main()
