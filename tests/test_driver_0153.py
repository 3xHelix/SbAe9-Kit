# SPDX-License-Identifier: GPL-2.0-only
"""Driver 0.15.3 (kit 0.10.0): the fake card greys nothing, the AE-9 keeps an
SBX write in Direct Mode, and the dumps move to ~/ae-dumps."""

import os
import shutil
import tempfile
import unittest

from sbae9kit import ae9
from sbae9kit import mixer as alsa
from sbae9kit.testing.mixer import FakeMixer


class NothingGreyed(unittest.TestCase):

    def mixer(self, **kw):
        m = FakeMixer(0, **kw)
        self.addCleanup(m.close)
        return m

    def test_default_greys_nothing(self):
        m = self.mixer()
        self.assertFalse(m.greys)
        self.assertFalse(any(c.inactive for c in m.controls.values()))
        m.read_events()
        m.direct_mode(sbx=False)
        m.external("Scout Mode Switch", True)
        self.assertFalse(any(c.inactive for c in m.controls.values()))
        self.assertFalse([e for e in m.read_events() if e[1] == alsa.EVENT_MASK_INFO])

    def test_ae9_sbx_write_in_direct_mode_is_kept(self):
        m = self.mixer()
        m.direct_mode(sbx=False)
        m.set("SBX Switch", True)
        self.assertTrue(m.get("SBX Switch"))
        self.assertFalse(m.heard()["effects"])           # kept, not heard until Direct Mode is off
        m.dsp_mode()
        self.assertTrue(m.heard()["effects"])

    def test_heard_is_the_drivers_rule(self):
        m = self.mixer()
        m.dsp_mode(sbx=False)
        m.external("Scout Mode Switch", True)
        self.assertEqual(m.heard(), {"sbx": True, "effects": False, "eq": False})
        m.external("Scout Mode Switch", False)
        self.assertTrue(m.heard()["eq"])                 # the EQ alone
        m.external("Direct Mode Switch", True)
        self.assertEqual(m.heard(), {"sbx": False, "effects": False, "eq": False})

    def test_before_0_15_3(self):
        m = self.mixer(greys=True)
        self.assertTrue(m.sbx_lock)
        m.direct_mode(sbx=False)
        self.assertTrue(m.controls["SBX Switch"].inactive)
        m.set("SBX Switch", True)
        self.assertFalse(m.get("SBX Switch"))            # locked, snaps back


class Dumps(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="kit-dumps-")
        self.addCleanup(shutil.rmtree, self.home, True)

    def touch(self, *parts):
        p = os.path.join(self.home, *parts)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").close()
        return p

    def test_new_folder_first_old_kept(self):
        new = self.touch("ae-dumps", "ae7-dump-20261231-010203.txt")
        old = self.touch("ae9-dumps", "ae9-dump-20261201-000000.txt")
        self.touch("ae-dumps", "notes.txt")
        rep = self.touch("ae-dumps", "ae5-report-20261231-020000.tar.gz")
        os.makedirs(os.path.join(self.home, "ae-dumps", "ae5-report-20261231-020000"))
        self.assertEqual(ae9.dump_dirs(self.home), [os.path.join(self.home, d) for d in ae9.DUMP_DIRS])
        self.assertEqual(ae9.dump_files(self.home), [new, old])
        self.assertEqual(ae9.dump_files(self.home, reports=True), [rep])

    def test_the_link_counts_once(self):
        f = self.touch("ae-dumps", "ae9-dump-20261231-010203.txt")
        os.symlink("ae-dumps", os.path.join(self.home, "ae9-dumps"))
        self.assertEqual(ae9.dump_dirs(self.home), [os.path.join(self.home, "ae-dumps")])
        self.assertEqual(ae9.dump_files(self.home), [f])

    def test_none(self):
        self.assertEqual((ae9.dump_dirs(self.home), ae9.dump_files(self.home)), ([], []))


if __name__ == "__main__":
    unittest.main()
