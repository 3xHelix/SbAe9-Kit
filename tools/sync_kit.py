#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Copy the kit into an app, byte for byte, with a MANIFEST of hashes.

    python3 tools/sync_kit.py ~/Projects/SbAe9-SBC ~/Projects/SbAe9-AudioMon

Replaces <app>/sbae9kit/ with this repo's sbae9kit/ and writes
<app>/sbae9kit/MANIFEST (kit version, this repo's commit, a sha256 per
file). The app's tests check the copy against it (sbae9kit.vendor.verify),
so the kit is only ever changed here.

Syncs only from a committed sbae9kit/: no uncommitted edits and no files
git doesn't track (they'd be copied under a clean-looking commit). For a
draft, test copy, --allow-dirty syncs anyway; its MANIFEST says "-dirty",
and the app's verify() rejects it unless SBAE9KIT_ALLOW_DIRTY=1.
The app folder must already exist.
"""

import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from sbae9kit import KIT_VERSION, vendor  # noqa: E402

SRC = os.path.join(ROOT, "sbae9kit")


def commit(dirty):
    """This repo's commit, with "-dirty" when sbae9kit/ itself has
    uncommitted files (edits elsewhere in the repo don't count)."""
    try:
        head = subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=5).stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        head = "unknown"
    return head + ("-dirty" if dirty else "")


def unclean():
    """What's in sbae9kit/ that isn't committed: [] if it's clean."""
    try:
        status = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--", "sbae9kit"],
                                capture_output=True, text=True, timeout=5, check=True).stdout
        tracked = set(subprocess.run(["git", "-C", ROOT, "ls-files", "--", "sbae9kit"],
                                     capture_output=True, text=True, timeout=5, check=True).stdout.split("\n"))
    except (OSError, subprocess.SubprocessError) as e:
        return [f"can't ask git: {e}"]
    out = [line for line in status.splitlines() if line.strip()]
    # files the sync would copy that git doesn't track, ignored ones included
    out += [f"not in git: sbae9kit/{n}" for n in vendor.files(SRC) if f"sbae9kit/{n}" not in tracked]
    return out


def sync(app, dirty):
    dest = os.path.join(app, "sbae9kit")
    tmp = dest + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    for name in vendor.files(SRC):
        target = os.path.join(tmp, *name.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(os.path.join(SRC, *name.split("/")), target)
    with open(os.path.join(tmp, "MANIFEST"), "w") as f:
        f.write("# sbae9kit, vendored from SbAe9-Kit by tools/sync_kit.py. Don't edit here.\n")
        f.write(f"kit {KIT_VERSION}\ncommit {commit(dirty)}\n")
        for name in vendor.files(tmp):
            f.write(f"{name} {vendor.digest(os.path.join(tmp, *name.split('/')))}\n")
    shutil.rmtree(dest, ignore_errors=True)
    os.rename(tmp, dest)
    problems = vendor.verify(dest, allow_dirty=dirty)
    print(f"{dest}: kit {KIT_VERSION} ({commit(dirty)})" + (f", PROBLEMS: {problems}" if problems else ""))
    return not problems


if __name__ == "__main__":
    args = sys.argv[1:]
    allow_dirty = "--allow-dirty" in args
    apps = [a for a in args if a != "--allow-dirty"]
    if not apps:
        sys.exit(__doc__)
    missing = [a for a in apps if not os.path.isdir(a)]
    if missing:
        sys.exit(f"no such app folder: {', '.join(missing)}")
    problems = unclean()
    if problems and not allow_dirty:
        sys.exit("sbae9kit/ isn't committed (commit it, or --allow-dirty for a test copy):\n  "
                 + "\n  ".join(problems))
    sys.exit(0 if all(sync(os.path.abspath(a), bool(problems)) for a in apps) else 1)
