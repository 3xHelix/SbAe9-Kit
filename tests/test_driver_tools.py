"""The driver's commands by whichever name is installed (kit 0.8.3): driver
0.15.1 renames ae9-<x> to ae-<x> and keeps the old names as links."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from sbae9kit import ae9, boards  # noqa: E402


def which_of(*installed):
    return lambda name: f"/usr/bin/{name}" if name in installed else None


NEW = which_of("ae-reload", "ae9-reload", "ae-get-firmware", "ae9-get-firmware", "ae-ae7-enable", "ae9-ae7-enable",
               "ae-ae5-enable", "ae9-ae5-enable")          # 0.15.1: both, old ones links
OLD = which_of("ae9-reload", "ae9-get-firmware", "ae9-ae7-enable", "ae9-ae5-enable")   # 0.15.0 and earlier
NONE = which_of()


class DriverTools(unittest.TestCase):

    def test_new_name_first(self):
        self.assertEqual(boards.driver_tool("reload", NEW), "/usr/bin/ae-reload")
        self.assertEqual(boards.tool_name("ae7-enable", NEW), "ae-ae7-enable")

    def test_old_name_on_older_drivers(self):
        self.assertEqual(boards.driver_tool("reload", OLD), "/usr/bin/ae9-reload")
        self.assertEqual(boards.tool_name("reload", OLD), "ae9-reload")

    def test_neither(self):
        self.assertIsNone(boards.driver_tool("reload", NONE))
        self.assertEqual(boards.tool_name("hp-profile", NONE), "ae9-hp-profile")

    def test_only_the_new_one(self):          # after 0.16.0 drops the links
        only = which_of("ae-reload")
        self.assertEqual(boards.driver_tool("reload", only), "/usr/bin/ae-reload")

    def test_opt_in_lines(self):
        self.assertEqual(boards.enable_command("ae7", NEW), "sudo ae-ae7-enable")
        self.assertEqual(boards.status_command("ae5", NEW), "ae-ae5-enable --status")
        self.assertEqual(boards.enable_command("ae5", OLD), boards.AE5_ENABLE)
        self.assertEqual(boards.status_command("ae7", OLD), boards.AE7_STATUS)
        self.assertEqual(boards.enable_command("ae7", NONE), boards.AE7_ENABLE)
        with self.assertRaises(ValueError):
            boards.enable_command("ae9", NEW)

    def test_waiting_info(self):
        for key, states in boards.WAITING.items():
            for state, (text, command, reboot) in states.items():
                with self.subTest(key=key, state=state):
                    empty = os.path.join(os.sep, "nonexistent-kit-root")   # not this PC's firmware
                    self.assertEqual(boards.waiting_info(key, state, OLD, empty), (text, command, reboot))
                    new = boards.waiting_info(key, state, NEW, empty)[1]
                    self.assertTrue(new.startswith("sudo ae-" if reboot else "ae-"), new)

    def test_constants_keep_the_old_names(self):
        self.assertEqual(boards.AE7_ENABLE, "sudo ae9-ae7-enable")
        self.assertEqual(boards.AE5_STATUS, "ae9-ae5-enable --status")
        self.assertEqual(ae9.RELOAD_NOTICE, "ae9-reload")     # the notice file isn't renamed

    def test_reexported_from_ae9(self):
        for name in ("driver_tool", "tool_name", "enable_command", "status_command", "waiting_info"):
            self.assertIs(getattr(ae9, name), getattr(boards, name))


if __name__ == "__main__":
    unittest.main()
