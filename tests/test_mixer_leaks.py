# SPDX-License-Identifier: GPL-2.0-only
"""sbae9kit.mixer frees what it allocates: every ALSA object, the control
handle and the element list's space, on every path. libasound is replaced
by a counting fake: no card, no real ALSA calls."""

import ctypes
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sbae9kit import mixer as alsa  # noqa: E402


class FakeAsound:
    """Counts what is allocated and freed. Pointers are fake addresses."""

    KINDS = ("id", "info", "value", "event", "list")

    def __init__(self, controls=3, fail_malloc=None, fail_list=False):
        self.live = {}           # address -> kind
        self.freed = []          # kinds, in order
        self.space = set()       # lists with entry space
        self.handles = set()
        self.closes = 0
        self.controls = controls
        self.fail_malloc = fail_malloc
        self.fail_list = fail_list
        self._next = 0x1000

    def _new(self, kind):
        def malloc(pp):
            if kind == self.fail_malloc:
                return -12
            self._next += 0x10
            self.live[self._next] = kind
            ctypes.cast(pp, ctypes.POINTER(ctypes.c_void_p))[0] = self._next
            return 0
        return malloc

    def _free(self, kind):
        def free(p):
            addr = p.value if isinstance(p, ctypes.c_void_p) else p
            assert self.live.pop(addr) == kind, f"freed a {kind} that wasn't live"
            self.freed.append(kind)
        return free

    def open(self, pp, name, mode):
        self._next += 0x10
        self.handles.add(self._next)
        ctypes.cast(pp, ctypes.POINTER(ctypes.c_void_p))[0] = self._next
        return 0

    def close(self, h):
        addr = h.value if isinstance(h, ctypes.c_void_p) else h
        self.handles.remove(addr)
        self.closes += 1
        return 0

    def _addr(self, p):
        return p.value if isinstance(p, ctypes.c_void_p) else p

    def patches(self):
        f = {
            "snd_ctl_open": self.open, "snd_ctl_close": self.close,
            "snd_ctl_elem_list": lambda h, lst: -5 if self.fail_list else 0,
            "snd_ctl_elem_list_get_count": lambda lst: self.controls,
            "snd_ctl_elem_list_alloc_space": lambda lst, n: self.space.add(self._addr(lst)) or 0,
            "snd_ctl_elem_list_free_space": lambda lst: self.space.remove(self._addr(lst)),
            "snd_ctl_elem_list_get_used": lambda lst: self.controls,
            "snd_ctl_elem_list_get_numid": lambda lst, i: i + 1,
            "snd_ctl_elem_list_get_name": lambda lst, i: f"Control {i}".encode(),
        }
        for kind, name in zip(self.KINDS, ("elem_id", "elem_info", "elem_value", "event", "elem_list")):
            f[f"snd_ctl_{name}_malloc"] = self._new(kind)
            f[f"snd_ctl_{name}_free"] = self._free(kind)
        return [mock.patch.object(alsa, k, v) for k, v in f.items()] + [
            mock.patch.object(alsa.Mixer, "_load_info", lambda self, c: None)]

    def clean(self):
        return not self.live and not self.space and not self.handles


class MixerFreesEverything(unittest.TestCase):

    def fake(self, **kw):
        lib = FakeAsound(**kw)
        for p in lib.patches():
            p.start()
            self.addCleanup(p.stop)
        return lib

    def test_close_frees_the_four_objects_and_the_handle(self):
        lib = self.fake()
        m = alsa.Mixer(0)
        self.assertEqual(sorted(lib.live.values()), ["event", "id", "info", "value"])
        self.assertEqual(len(m.controls), 3)
        m.close()
        self.assertTrue(lib.clean(), lib.live)
        self.assertEqual(lib.closes, 1)

    def test_a_second_close_does_nothing(self):
        lib = self.fake()
        m = alsa.Mixer(0)
        m.close()
        freed = list(lib.freed)
        m.close()
        self.assertEqual((lib.freed, lib.closes), (freed, 1))

    def test_many_mixers_leave_nothing(self):
        lib = self.fake()
        for _ in range(100):
            alsa.Mixer(0).close()
        self.assertTrue(lib.clean())
        self.assertEqual(lib.freed.count("list"), 100)

    def test_setup_failing_partway_frees_what_it_had_and_closes(self):
        for kind in ("id", "info", "value", "event"):
            with self.subTest(fails=kind):
                lib = FakeAsound(fail_malloc=kind)
                ps = lib.patches()
                for p in ps:
                    p.start()
                try:
                    with self.assertRaises(MemoryError):
                        alsa.Mixer(0)
                finally:
                    for p in ps:
                        p.stop()
                self.assertTrue(lib.clean(), lib.live)
                self.assertEqual(lib.closes, 1)

    def test_the_first_scan_failing_frees_everything_and_keeps_its_error(self):
        lib = self.fake(fail_list=True)
        with self.assertRaises(alsa.AlsaError) as e:
            alsa.Mixer(0)
        self.assertEqual(e.exception.errno, 5)
        self.assertTrue(lib.clean(), lib.live)

    def test_rescan_raising_mid_loop_frees_the_list_and_its_space(self):
        lib = self.fake()
        m = alsa.Mixer(0)
        boom = RuntimeError("info failed")
        with mock.patch.object(alsa.Mixer, "_load_info", side_effect=[None, boom]):
            with self.assertRaises(RuntimeError) as e:
                m.rescan()
        self.assertIs(e.exception, boom)
        self.assertFalse(lib.space)
        self.assertNotIn("list", lib.live.values())
        m.close()
        self.assertTrue(lib.clean())

    def test_rescan_frees_no_space_it_never_got(self):
        lib = self.fake()
        m = alsa.Mixer(0)
        with mock.patch.object(alsa, "snd_ctl_elem_list_alloc_space", lambda lst, n: -12):
            with self.assertRaises(MemoryError):
                m.rescan()
        self.assertFalse(lib.space)
        m.close()
        self.assertTrue(lib.clean())

    def test_the_kit_declares_the_free_functions(self):
        for name in ("snd_ctl_elem_id_free", "snd_ctl_elem_info_free",
                     "snd_ctl_elem_value_free", "snd_ctl_event_free"):
            fn = getattr(alsa, name)
            self.assertIsNone(fn.restype, name)
            self.assertEqual(fn.argtypes, [ctypes.c_void_p], name)


if __name__ == "__main__":
    unittest.main()
