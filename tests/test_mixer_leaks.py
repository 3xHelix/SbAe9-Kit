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
            # the fake pointers must never reach the real libasound
            "snd_ctl_elem_id_set_numid": lambda id_, numid: None,
            "snd_ctl_elem_value_set_id": lambda val, id_: None,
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

    def test_out_of_memory_is_an_oserror_and_a_memoryerror(self):
        lib = self.fake(fail_malloc="info")
        with self.assertRaises(OSError) as e:
            alsa.Mixer(0)
        self.assertIsInstance(e.exception, alsa.AlsaError)
        self.assertIsInstance(e.exception, MemoryError)
        self.assertEqual(e.exception.errno, 12)   # ENOMEM
        self.assertTrue(lib.clean())

    def test_the_kit_declares_the_free_functions(self):
        for name in ("snd_ctl_elem_id_free", "snd_ctl_elem_info_free",
                     "snd_ctl_elem_value_free", "snd_ctl_event_free"):
            fn = getattr(alsa, name)
            self.assertIsNone(fn.restype, name)
            self.assertEqual(fn.argtypes, [ctypes.c_void_p], name)


class MixerAfterClose(unittest.TestCase):
    """libasound aborts the process on a closed handle: the kit raises first."""

    def setUp(self):
        self.lib = FakeAsound()
        for p in self.lib.patches():
            p.start()
            self.addCleanup(p.stop)
        self.m = alsa.Mixer(0)
        self.m.close()

    def test_every_call_raises_enodev(self):
        calls = {"get": ("Control 0",), "get_iec958": ("Control 0",), "set": ("Control 0", 1),
                 "set_iec958": ("Control 0", b"\0"), "rescan": (), "refresh_info": (1,),
                 "subscribe": (), "read_events": ()}
        for name, args in calls.items():
            with self.subTest(call=name):
                with self.assertRaises(alsa.AlsaError) as e:
                    getattr(self.m, name)(*args)
                self.assertEqual(e.exception.errno, 19)   # ENODEV, an OSError
        self.assertTrue(self.lib.clean())

    def test_has_still_answers(self):
        self.assertTrue(self.m.has("Control 0"))


class MixerSet(unittest.TestCase):

    def setUp(self):
        self.lib = FakeAsound()
        for p in self.lib.patches():
            p.start()
            self.addCleanup(p.stop)
        self.m = alsa.Mixer(0)
        self.addCleanup(self.m.close)

    def test_set_refuses_iec958_bytes_and_int64(self):
        writes = []
        with mock.patch.object(alsa, "snd_ctl_elem_write", lambda h, v: writes.append(1) or 0), \
                mock.patch.object(alsa, "snd_ctl_elem_read", lambda h, v: 0):
            for t in (alsa.TYPE_BYTES, alsa.TYPE_IEC958, 6):   # 6: INTEGER64
                self.m.controls["Control 0"].type = t
                with self.subTest(type=t), self.assertRaises(TypeError):
                    self.m.set("Control 0", 1)
        self.assertEqual(writes, [])

    def test_calls_take_turns(self):
        seen = []
        with mock.patch.object(alsa, "snd_ctl_elem_read",
                               lambda h, v: seen.append(self.m._lock._is_owned()) or 0), \
                mock.patch.object(alsa, "snd_ctl_elem_value_get_integer", lambda v, ch: 7):
            self.m.controls["Control 0"].type = alsa.TYPE_INTEGER
            self.assertEqual(self.m.get("Control 0"), 7)
        self.assertEqual(seen, [True])


class CardNames(unittest.TestCase):
    """snd_card_get_longname hands back a strdup'd string: the kit frees it."""

    def test_longname_is_copied_and_freed(self):
        libc = ctypes.CDLL(None)
        libc.strdup.restype = ctypes.c_void_p
        libc.strdup.argtypes = [ctypes.c_char_p]
        given, freed = [], []

        def longname(index, pp):
            p = libc.strdup("Creative Labs Sound Blaster AE-9 at 0x1 irq 4".encode())
            given.append(p)
            ctypes.cast(pp, ctypes.POINTER(ctypes.c_void_p))[0] = p
            return 0

        real_free = alsa._libc.free
        with mock.patch.object(alsa, "snd_card_get_longname", longname), \
                mock.patch.object(alsa, "_libc", mock.Mock(free=lambda p: (freed.append(p.value), real_free(p)))):
            self.assertEqual(alsa.card_longname(3), "Creative Labs Sound Blaster AE-9 at 0x1 irq 4")
        self.assertEqual(freed, given)

    def test_no_name_frees_nothing(self):
        with mock.patch.object(alsa, "snd_card_get_longname", lambda i, pp: -19), \
                mock.patch.object(alsa, "_libc") as libc:
            self.assertEqual(alsa.card_longname(9), "")
        libc.free.assert_not_called()


if __name__ == "__main__":
    unittest.main()
