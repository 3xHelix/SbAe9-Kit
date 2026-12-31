# SPDX-License-Identifier: GPL-2.0-only
"""An AE-7 / AE-5 opted in without the DSP firmware (kit 0.9.2; driver 0.15.2
checks it first): waiting() says "firmware", not "support off"."""

import os
import shutil
import tempfile
import unittest

from sbae9kit import ae9, boards, testing


class FirmwareWait(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="kit-fw-")
        self.addCleanup(shutil.rmtree, self.root, True)
        old = boards.ROOT
        self.addCleanup(setattr, boards, "ROOT", old)

    def ae5(self, driver=None):
        d = os.path.join(self.root, "sys", "bus", "pci", "devices", "0000:05:00.0")
        os.makedirs(d)
        for f, v in (("vendor", 0x1102), ("device", 0x0012), ("subsystem_vendor", 0x1102),
                     ("subsystem_device", 0x0191)):
            with open(os.path.join(d, f), "w") as fh:
                fh.write(f"0x{v:04x}\n")
        if driver:
            drv = os.path.join(self.root, "sys", "bus", "pci", "drivers", driver)
            os.makedirs(drv, exist_ok=True)
            os.symlink(drv, os.path.join(d, "driver"))

    def test_ae7_tsi381_on_the_kernel(self):
        testing.fake_ae7_pci(self.root, "snd_hda_intel")
        self.assertEqual(boards.waiting("ae7"), "kernel")           # support off
        testing.fake_opt_in(self.root, "ae7", firmware=False)
        self.assertEqual(boards.waiting("ae7"), "firmware")
        testing.fake_opt_in(self.root, "ae7", firmware=True)
        self.assertEqual(boards.waiting("ae7"), "kernel")           # firmware there: as before

    def test_ae7_asmedia_on_no_driver(self):
        testing.fake_ae7_pci(self.root, None)
        testing.fake_opt_in(self.root, "ae7", firmware=False)
        self.assertEqual(boards.ae7_waiting(), "firmware")
        testing.fake_opt_in(self.root, "ae7")
        self.assertEqual(boards.ae7_waiting(), "unbound")

    def test_ours_needs_nothing(self):
        testing.fake_ae7_pci(self.root, boards.DRIVER)
        testing.fake_opt_in(self.root, "ae7", firmware=False)
        self.assertIsNone(boards.waiting("ae7"))

    def test_ae5(self):
        self.ae5("snd_hda_intel")
        testing.fake_opt_in(self.root, "ae5", firmware=False)
        self.assertEqual(boards.waiting("ae5", self.root), "firmware")
        testing.fake_opt_in(self.root, "ae5", on=False, firmware=False)
        self.assertEqual(boards.waiting("ae5", self.root), "kernel")   # opt-in off: as before

    def test_one_image_missing_is_missing(self):
        testing.fake_opt_in(self.root, "ae5")
        self.assertFalse(boards.firmware_missing(self.root))
        os.remove(os.path.join(self.root, "lib/firmware", boards.FIRMWARE_FILES[1]))
        self.assertTrue(boards.firmware_missing(self.root))
        for d in ("lib/firmware/updates", "etc/firmware"):     # any of the dirs will do
            p = os.path.join(self.root, d, boards.FIRMWARE_FILES[1])
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w").close()
            self.assertFalse(boards.firmware_missing(self.root))
            os.remove(p)

    def test_udev_rule_counts_as_opted_in(self):
        p = os.path.join(self.root, boards.OPT_IN_FILES["ae7"][1])
        os.makedirs(os.path.dirname(p))
        open(p, "w").close()
        self.assertTrue(boards.opted_in("ae7", self.root))
        self.assertFalse(boards.opted_in("ae5", self.root))

    def test_words_and_command(self):
        for key in ("ae7", "ae5"):
            text, command, reboot = ae9.waiting_info(key, "firmware", which=lambda n: None,
                                                     root=self.root)
            self.assertIn("support is on", text)
            self.assertIn("firmware isn't installed", text)
            self.assertEqual(command, f"sudo ae9-get-firmware {boards.FIRMWARE_INSTALLER}")
            self.assertTrue(reboot)
            self.assertEqual(boards.WAITING[key]["firmware"][1], boards.FIRMWARE_COMMAND)
        new = ae9.waiting_info("ae7", "firmware", root=self.root,
                               which=lambda n: "/usr/local/bin/" + n if n.startswith("ae-") else None)
        self.assertTrue(new[1].startswith("sudo ae-get-firmware "))
        self.assertIn("ASMedia", boards.AE7_WAITING["firmware"][0])
        self.assertNotIn("ASMedia", boards.AE5_WAITING["firmware"][0])

    def test_old_place_offers_the_opt_in_command(self):
        # the driver takes root-level copies; the hand-over doesn't (SBAE9)
        self.ae5("snd_hda_intel")
        testing.fake_opt_in(self.root, "ae5", firmware=False)
        os.makedirs(os.path.join(self.root, "lib/firmware"), exist_ok=True)
        for (rel, size) in boards.OLD_FIRMWARE:
            with open(os.path.join(self.root, rel), "wb") as f:
                f.write(b"\0" * size)
        self.assertEqual(boards.waiting("ae5", self.root), "firmware")
        self.assertTrue(boards.old_firmware(self.root))
        info = ae9.waiting_info("ae5", "firmware", which=lambda n: None, root=self.root)
        self.assertEqual(info[1:], ("sudo ae9-ae5-enable", True))
        # the linux-firmware AE-5/AE-7 file has the same name, another size
        with open(os.path.join(self.root, boards.OLD_FIRMWARE[0][0]), "wb") as f:
            f.write(b"\0" * 10)
        self.assertFalse(boards.old_firmware(self.root))
        info = ae9.waiting_info("ae5", "firmware", which=lambda n: None, root=self.root)
        self.assertTrue(info[1].startswith("sudo ae9-get-firmware "))


if __name__ == "__main__":
    unittest.main()
