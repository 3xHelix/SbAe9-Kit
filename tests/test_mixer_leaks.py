# SPDX-License-Identifier: GPL-2.0-only
"""sbae9kit.mixer frees what it allocates: every ALSA object, the control
handle and the element list's space, on every path. libasound is replaced
by a counting fake: no card, no real ALSA calls."""

import ctypes
import errno
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sbae9kit import mixer as alsa  # noqa: E402


class FakeAsound:
    """Counts what is allocated and freed. Pointers are fake addresses."""

    KINDS = ("id", "info", "value", "event", "list", "card")

    def __init__(self, controls=3, fail_malloc=None, fail_list=False, ids=None):
        # ids: [(name, iface, device, subdevice, index)] for each control, in
        # numid order; by default "Control 0", "Control 1"... on the mixer
        self.ids = ids or [(f"Control {i}", alsa.IFACE_MIXER, 0, 0, 0) for i in range(controls)]
        controls = len(self.ids)
        self.live = {}           # address -> kind
        self.freed = []          # kinds, in order
        self.space = set()       # lists with entry space
        self.handles = set()
        self.closes = 0
        self.controls = controls
        self.fail_malloc = fail_malloc
        self.fail_list = fail_list
        self.gone = False        # the card is gone: snd_ctl_card_info fails too
        self.read_err = 0        # what snd_ctl_read and snd_ctl_elem_read/write return
        self.events = []         # [(numid, mask)] for snd_ctl_read to hand over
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

    def _read(self, h, ev):
        if self.events:
            self._ev = self.events.pop(0)
            return 1
        return self.read_err or -errno.EAGAIN

    def _addr(self, p):
        return p.value if isinstance(p, ctypes.c_void_p) else p

    def patches(self):
        self.calls = []
        f = {
            "snd_ctl_open": self.open, "snd_ctl_close": self.close,
            "snd_ctl_elem_list": lambda h, lst: -5 if self.fail_list else 0,
            "snd_ctl_elem_list_get_count": lambda lst: self.controls,
            "snd_ctl_elem_list_alloc_space": lambda lst, n: self.space.add(self._addr(lst)) or 0,
            "snd_ctl_elem_list_free_space": lambda lst: self.space.remove(self._addr(lst)),
            "snd_ctl_elem_list_get_used": lambda lst: self.controls,
            "snd_ctl_elem_list_get_numid": lambda lst, i: i + 1,
            "snd_ctl_elem_list_get_name": lambda lst, i: self.ids[i][0].encode(),
            "snd_ctl_elem_list_get_interface": lambda lst, i: self.ids[i][1],
            "snd_ctl_elem_list_get_device": lambda lst, i: self.ids[i][2],
            "snd_ctl_elem_list_get_subdevice": lambda lst, i: self.ids[i][3],
            "snd_ctl_elem_list_get_index": lambda lst, i: self.ids[i][4],
            # the fake pointers must never reach the real libasound
            "snd_ctl_elem_id_set_numid": lambda id_, numid: None,
            "snd_ctl_elem_value_set_id": lambda val, id_: self.calls.append("set_id"),
            "snd_ctl_elem_value_clear": lambda val: self.calls.append("clear"),
        }
        f.update({
            "snd_ctl_card_info": lambda h, info: -errno.ENODEV if self.gone else 0,
            "snd_ctl_read": self._read,
            "snd_ctl_event_get_type": lambda ev: 0,
            "snd_ctl_event_elem_get_numid": lambda ev: self._ev[0],
            "snd_ctl_event_elem_get_mask": lambda ev: self._ev[1],
            "snd_ctl_elem_read": lambda h, val: self.read_err,
            "snd_ctl_elem_write": lambda h, val: self.read_err,
            "snd_ctl_elem_value_get_boolean": lambda val, ch: 1,
            "snd_ctl_elem_value_set_boolean": lambda val, ch, v: None,
        })
        for kind, name in zip(self.KINDS, ("elem_id", "elem_info", "elem_value", "event", "elem_list",
                                           "card_info")):
            f[f"snd_ctl_{name}_malloc"] = self._new(kind)
            f[f"snd_ctl_{name}_free"] = self._free(kind)
        return [mock.patch.object(alsa, k, v) for k, v in f.items()] + [
            mock.patch.object(alsa.Mixer, "_load_info", lambda self, c: None)]

    calls = None   # set per instance in patches()

    def clean(self):
        return not self.live and not self.space and not self.handles


class LosingTheCard(unittest.TestCase):
    """CardLost when the card is gone (its card info fails too); a plain
    AlsaError(ENODEV) when only its codecs stopped answering."""

    def mixer(self):
        lib = FakeAsound(ids=[("Master Playback Switch", alsa.IFACE_MIXER, 0, 0, 0)])
        for p in lib.patches():
            p.start()
            self.addCleanup(p.stop)
        m = alsa.Mixer(0)
        m.controls["Master Playback Switch"].type = alsa.TYPE_BOOLEAN   # _load_info is patched out
        self.addCleanup(m.close)
        return lib, m

    def test_gone_while_reading_events(self):
        lib, m = self.mixer()
        lib.events = [(1, alsa.EVENT_MASK_VALUE)]
        lib.read_err, lib.gone = -errno.ENODEV, True
        self.assertEqual(m.read_events(), [(1, alsa.EVENT_MASK_VALUE)])   # what came first
        self.assertFalse(m.lost)
        with self.assertRaises(alsa.CardLost) as e:
            m.read_events()
        self.assertEqual(e.exception.errno, errno.ENODEV)
        self.assertIsInstance(e.exception, OSError)
        self.assertTrue(m.lost)
        self.assertTrue(lib.clean(), lib.live)     # let go of the card at once
        for call in (m.read_events, m.rescan, lambda: m.get("Master Playback Switch"),
                     lambda: m.set("Master Playback Switch", True)):
            with self.assertRaises(alsa.CardLost):
                call()
        m.close()   # still fine

    def test_each_access_starts_from_a_clean_value(self):
        # the kernel copies our value buffer in, and a driver's get fills only
        # what it knows (an IEC958 mask: 1-2 of 24 bytes): clear it, then set
        # the id (clearing wipes the id too), on every get and set (kit 0.7.3)
        lib, m = self.mixer()
        m.get("Master Playback Switch")
        m.set("Master Playback Switch", True)
        self.assertEqual(lib.calls[-4:], ["clear", "set_id", "clear", "set_id"])

    def test_gone_on_a_write_or_read(self):
        for call in (lambda m: m.set("Master Playback Switch", True), lambda m: m.get("Master Playback Switch")):
            lib, m = self.mixer()
            lib.read_err, lib.gone = -errno.ENODEV, True
            with self.assertRaises(alsa.CardLost):
                call(m)
            self.assertTrue(m.lost and lib.clean())

    def test_not_answering_is_a_plain_enodev(self):
        lib, m = self.mixer()
        lib.read_err = -errno.ENODEV    # the write fails; the card is still there
        with self.assertRaises(alsa.AlsaError) as e:
            m.set("Master Playback Switch", True)
        self.assertNotIsInstance(e.exception, alsa.CardLost)
        self.assertEqual(e.exception.errno, errno.ENODEV)
        self.assertFalse(m.lost)
        lib.read_err = 0
        self.assertTrue(m.get("Master Playback Switch"))   # still open
        self.assertEqual(len(lib.handles), 1)               # the card wasn't let go

    def test_other_read_errors_end_the_read_as_before(self):
        lib, m = self.mixer()
        lib.read_err = -errno.EIO
        self.assertEqual(m.read_events(), [])
        self.assertFalse(m.lost)

    def test_one_control_removed_is_an_event(self):
        lib, m = self.mixer()
        lib.events = [(1, alsa.EVENT_MASK_REMOVE)]
        self.assertEqual(m.read_events(), [(1, alsa.EVENT_MASK_REMOVE)])
        self.assertFalse(m.lost)

    def test_closed_is_not_lost(self):
        lib, m = self.mixer()
        m.close()
        with self.assertRaises(alsa.AlsaError) as e:
            m.read_events()
        self.assertNotIsInstance(e.exception, alsa.CardLost)


class SameNames(unittest.TestCase):
    """The AE-9 has two "Playback Channel Map" (numid 1 on PCM device 0,
    numid 6 on device 4): both are kept, and a bare name means device 0."""

    def mixer(self, ids):
        lib = FakeAsound(ids=ids)
        for p in lib.patches():
            p.start()
            self.addCleanup(p.stop)
        m = alsa.Mixer(0)
        self.addCleanup(m.close)
        return m

    def test_both_are_kept_and_the_name_means_device_0(self):
        cm, pcm = "Playback Channel Map", alsa.IFACE_PCM
        for ids in ([(cm, pcm, 0, 0, 0), ("Master Playback Volume", alsa.IFACE_MIXER, 0, 0, 0), (cm, pcm, 4, 0, 0)],
                    [(cm, pcm, 4, 0, 0), ("Master Playback Volume", alsa.IFACE_MIXER, 0, 0, 0), (cm, pcm, 0, 0, 0)]):
            with self.subTest(order=[i[2] for i in ids if i[0] == cm]):
                m = self.mixer(ids)
                self.assertEqual(len(m.by_numid), 3)
                self.assertEqual(list(m.controls), [cm, "Master Playback Volume"]
                                 if ids[0][2] == 0 else ["Master Playback Volume", cm])
                self.assertEqual(m.controls[cm].device, 0)
                self.assertEqual([(c.device, c.iface) for c in m.named(cm)],
                                 [(ids[0][2], pcm), (ids[2][2], pcm)])
                self.assertEqual(m.named("Nothing"), [])
                dev4 = next(c for c in m.named(cm) if c.device == 4)
                for key in (cm, dev4, dev4.numid, "Master Playback Volume"):
                    self.assertTrue(m.has(key))
                for key in ("Nothing", 99, ["not", "hashable"]):
                    self.assertFalse(m.has(key))
                self.assertIs(alsa.resolve(m.controls, m.by_numid, dev4.numid), dev4)
                self.assertIs(alsa.resolve(m.controls, m.by_numid, dev4), dev4)
                self.assertIs(alsa.resolve(m.controls, m.by_numid, cm), m.controls[cm])

    def test_rescan_refills_the_same_dicts(self):
        m = self.mixer(None)
        controls, by_numid = m.controls, m.by_numid
        m.rescan()
        self.assertIs(m.controls, controls)
        self.assertIs(m.by_numid, by_numid)
        self.assertEqual(len(controls), 3)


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
