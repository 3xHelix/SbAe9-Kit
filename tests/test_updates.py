# SPDX-License-Identifier: GPL-2.0-only
"""The update check, from SbAe9-SBC, with every app-specific value in an
UpdateConfig: stable releases only, compared with the running version; an
update installs only a download that matches its checksum and signature and
is the release it says it is. Never online here: GitHub's answers, the
downloads and ssh-keygen are made up."""

import dataclasses
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from sbae9kit import updates  # noqa: E402

RUNNING = "0.26.2"
KEY_LINE = 'sbae9-sbc-release namespaces="sbae9-sbc-release" ssh-ed25519 AAAAtest\n'
_TMP = tempfile.mkdtemp(prefix="kit-updates-")
SIGNERS = os.path.join(_TMP, "sbcommand", "release_signers")
CFG = None


def sbc_config(**kw):
    args = dict(repo="3xHelix/SbAe9-SBC", app_id="sbae9-sbc", version=RUNNING,
                package="sbcommand", signers_file=SIGNERS, cache=os.path.join(_TMP, "cache"))
    args.update(kw)
    return updates.UpdateConfig(**args)


def setUpModule():
    """A release key for the tests, and an ssh-keygen that's "installed": the
    fake run() answers for it."""
    global CFG
    os.makedirs(os.path.dirname(SIGNERS))
    with open(SIGNERS, "w") as f:
        f.write("# test key\n" + KEY_LINE)
    CFG = sbc_config()
    p = mock.patch.object(updates.shutil, "which",
                          lambda n: "/usr/bin/ssh-keygen" if n == "ssh-keygen" else None)
    p.start()
    unittest.addModuleCleanup(p.stop)
    unittest.addModuleCleanup(shutil.rmtree, _TMP, True)


def api(version="99.0.0", prerelease=False, notes="Pairs with SbAe9-Drv v0.14.1\n\n- New things",
        host=None, signed=True, cfg=None):
    cfg = cfg or CFG
    host = host or cfg.download_prefix
    name = cfg.tarball_name(version)
    assets = [{"name": name, "browser_download_url": f"{host}v{version}/{name}"},
              {"name": name + ".sha256", "browser_download_url": f"{host}v{version}/{name}.sha256"}]
    if signed:
        assets.append({"name": name + ".sig", "browser_download_url": f"{host}v{version}/{name}.sig"})
    return {"tag_name": f"v{version}", "prerelease": prerelease, "draft": False, "body": notes,
            "html_url": f"{cfg.releases_page}/tag/v{version}", "assets": assets}


def release(version="99.0.0", cfg=None, **kw):
    return updates.parse_release(api(version, cfg=cfg, **kw), cfg or CFG)


def tarball(version="99.0.0", inner_version=None, installer=True, cfg=None):
    cfg = cfg or CFG
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        files = {f"{cfg.package}/__init__.py": f'__version__ = "{inner_version or version}"\n'}
        if installer:
            files["install.sh"] = "#!/bin/sh\necho installed\n"
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"{cfg.asset_prefix}{version}/{name}")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class ConfigTest(unittest.TestCase):
    def test_sbc_and_audiomon(self):
        """Two apps, each with its own URLs, names and key."""
        sbc = CFG
        am = updates.UpdateConfig(repo="3xHelix/SbAe9-AudioMon", app_id="sbae9-audiomon",
                                  version="0.5.4", package="audiomon",
                                  signers_file=os.path.join(_TMP, "audiomon", "release_signers"))
        self.assertEqual(sbc.latest_url, "https://api.github.com/repos/3xHelix/SbAe9-SBC/releases/latest")
        self.assertEqual(am.latest_url,
                         "https://api.github.com/repos/3xHelix/SbAe9-AudioMon/releases/latest")
        self.assertEqual(sbc.download_prefix, "https://github.com/3xHelix/SbAe9-SBC/releases/download/")
        self.assertEqual(am.download_prefix,
                         "https://github.com/3xHelix/SbAe9-AudioMon/releases/download/")
        self.assertEqual(am.releases_page, "https://github.com/3xHelix/SbAe9-AudioMon/releases")
        self.assertEqual((sbc.namespace, sbc.signer), ("sbae9-sbc-release", "sbae9-sbc-release"))
        self.assertEqual((am.namespace, am.signer), ("sbae9-audiomon-release", "sbae9-audiomon-release"))
        self.assertEqual(sbc.user_agent, "SbAe9-SBC-update-check")
        self.assertEqual(am.user_agent, "SbAe9-AudioMon-update-check")
        self.assertEqual(sbc.tarball_name("1.2.3"), "SbAe9-SBC-1.2.3.tar.gz")
        self.assertEqual(am.tarball_name("1.2.3"), "SbAe9-AudioMon-1.2.3.tar.gz")
        self.assertEqual(am.user_install, os.path.expanduser("~/.local/share/sbae9-audiomon"))
        self.assertEqual(am.app_root, _TMP)                # the folder above the package
        self.assertEqual(am.version_file, os.path.join("audiomon", "__init__.py"))

    def test_user_agent_is_generic(self):
        """Only the app's name goes out: no user, host or path."""
        for cfg in (CFG, sbc_config(repo="3xHelix/SbAe9-AudioMon", app_id="sbae9-audiomon")):
            self.assertRegex(cfg.user_agent, r"^SbAe9-[A-Za-z]+-update-check$")
        seen = []

        class Answer(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(req, timeout):
            seen.append(dict(req.header_items()))
            return Answer(b"{}")
        with mock.patch.object(updates.urllib.request, "urlopen", urlopen):
            updates.getter(CFG)(CFG.latest_url, 100, "application/vnd.github+json")
        self.assertEqual(seen, [{"User-agent": "SbAe9-SBC-update-check",
                                 "Accept": "application/vnd.github+json"}])

    def test_network_errors_are_update_errors(self):   # kit 0.8.3
        import http.client
        for err in (http.client.IncompleteRead(b"x"), http.client.InvalidURL("bad"),
                    ConnectionResetError("reset")):
            def urlopen(req, timeout, err=err):
                raise err
            with mock.patch.object(updates.urllib.request, "urlopen", urlopen):
                with self.assertRaises(updates.UpdateError):
                    updates.getter(CFG)(CFG.latest_url, 100)

    def test_overrides(self):
        c = sbc_config(namespace="ns", signer="me", user_agent="ua", asset_prefix="X-",
                       user_install=os.path.join(_TMP, "inst"), app_root=os.path.join(_TMP, "r"))
        self.assertEqual((c.namespace, c.signer, c.user_agent), ("ns", "me", "ua"))
        self.assertEqual(c.tarball_name("1.0.0"), "X-1.0.0.tar.gz")
        self.assertEqual(c.app_root, os.path.join(_TMP, "r"))
        self.assertEqual(sbc_config(namespace="ns").signer, "ns")   # the signer follows it

    def test_cache_dir(self):
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": os.path.join(_TMP, "xdg")}):
            d = sbc_config(cache=None).cache_dir()
        self.assertEqual(d, os.path.join(_TMP, "xdg", "sbae9-sbc"))
        self.assertTrue(os.path.isdir(d))

    def test_no_qt_needed(self):
        """parse_release / verify / install don't load PySide6."""
        code = ("import sys; sys.modules['PySide6'] = None; from sbae9kit import updates; "
                "assert updates.UpdateError and updates.parse_release; print('ok')")
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "ok", r.stderr)

    def test_fetch_latest(self):
        asked = []

        def get(url, limit=0, accept=None):
            asked.append((url, accept))
            import json
            return json.dumps(api()).encode()
        self.assertEqual(updates.fetch_latest(CFG, get=get).version, "99.0.0")
        self.assertEqual(asked, [(CFG.latest_url, "application/vnd.github+json")])
        with self.assertRaisesRegex(updates.UpdateError, "couldn't be read"):
            updates.fetch_latest(CFG, get=lambda *a: b"not json")


class ReleaseTest(unittest.TestCase):
    def test_parsed(self):
        r = release()
        self.assertEqual(r.version, "99.0.0")
        self.assertEqual(r.driver, "0.14.1")
        self.assertTrue(r.newer())
        self.assertTrue(r.tarball_url.endswith("SbAe9-SBC-99.0.0.tar.gz"))

    def test_same_or_older_not_newer(self):
        self.assertFalse(release(RUNNING).newer())
        self.assertFalse(release("0.1.0").newer())
        self.assertTrue(release("0.26.10").newer("0.26.9"))

    def test_prerelease_refused(self):
        with self.assertRaises(updates.UpdateError):
            release(prerelease=True)

    def test_bad_tag_refused(self):
        with self.assertRaises(updates.UpdateError):
            updates.parse_release({"tag_name": "nightly"}, CFG)

    def test_suffixed_tag_refused(self):
        """"v0.27.0-rc1" would read as 0.27.0: the real 0.27.0 would never be newer."""
        for tag in ("v0.27.0-rc1", "v0.27.0+git5", "v0.27", "0.27.0.1"):
            with self.assertRaises(updates.UpdateError, msg=tag):
                updates.parse_release(dict(api(), tag_name=tag), CFG)
        self.assertEqual(updates.parse_release(dict(api(), tag_name="0.27.0"), CFG).version, "0.27.0")

    def test_downloads_only_from_the_repo(self):
        r = release(host="https://example.com/")
        self.assertIsNone(r.tarball_url)
        self.assertIsNone(r.sha_url)
        self.assertIsNone(r.sig_url)
        self.assertFalse(r.installable)

    def test_another_apps_release_not_taken(self):
        """SBC's config takes no AudioMon release: other repo, other tarball name."""
        am = sbc_config(repo="3xHelix/SbAe9-AudioMon", app_id="sbae9-audiomon", package="audiomon")
        self.assertFalse(updates.parse_release(api(cfg=am), CFG).installable)
        self.assertTrue(updates.parse_release(api(cfg=am), am).installable)

    def test_signed_and_unsigned(self):
        self.assertTrue(release().sig_url.endswith("SbAe9-SBC-99.0.0.tar.gz.sig"))
        self.assertTrue(release().installable)
        self.assertFalse(release(signed=False).installable)

    def test_release_key_file(self):
        self.assertTrue(updates.has_release_key(CFG))
        self.assertTrue(updates.has_release_key(SIGNERS))
        d = tempfile.mkdtemp(dir=_TMP)
        only_comments = os.path.join(d, "s")
        with open(only_comments, "w") as f:
            f.write("# no key yet\n\n")
        self.assertFalse(updates.has_release_key(only_comments))
        self.assertFalse(updates.has_release_key(os.path.join(d, "missing")))

    def test_driver_as_the_notes_word_it(self):
        notes = ("Pairs with\n[SbAe9-Drv v0.14.1](https://github.com/3xHelix/SbAe9-Drv/releases/"
                 "tag/v0.14.1), as 0.26.0 and 0.26.1 do.\n\n- Kit 0.4.6:")
        self.assertEqual(release(notes=notes).driver, "0.14.1")

    def test_driver_behind(self):
        r = release()
        self.assertTrue(r.driver_behind("0.14.0"))
        self.assertFalse(r.driver_behind("0.14.1"))
        self.assertFalse(r.driver_behind(None))       # not loaded: nothing to say
        self.assertFalse(release(notes="").driver_behind("0.1.0"))


class SweepTest(unittest.TestCase):
    def test_old_leftovers_go_and_the_rest_stay(self):
        base = tempfile.mkdtemp(dir=_TMP)
        now = time.time()
        for name, age in (("update-old", 2 * updates.DAY), ("update-new", 60), ("other", 2 * updates.DAY)):
            d = os.path.join(base, name)
            os.mkdir(d)
            open(os.path.join(d, "f"), "w").close()
            os.utime(d, (now - age, now - age))
        target = os.path.join(base, "keep")
        os.mkdir(target)
        os.symlink(target, os.path.join(base, "update-link"))
        os.utime(os.path.join(base, "update-link"), (now - 2 * updates.DAY,) * 2, follow_symlinks=False)
        updates.sweep(base, now=now)
        self.assertEqual(sorted(os.listdir(base)), ["keep", "other", "update-link", "update-new"])
        self.assertTrue(os.path.isdir(target))

    def test_missing_folder_is_fine(self):
        updates.sweep(os.path.join(_TMP, "no-such-dir"))


class InstallKindTest(unittest.TestCase):
    def test_kinds(self):
        with tempfile.TemporaryDirectory() as d:
            clone = os.path.join(d, "clone")
            os.makedirs(os.path.join(clone, ".git"))
            user = os.path.join(d, "share", "sbae9-sbc")
            os.makedirs(user)
            cfg = sbc_config(user_install=user)
            self.assertEqual(updates.install_kind(cfg, clone), "git")
            self.assertEqual(updates.install_kind(cfg, user), "user")
            self.assertEqual(updates.install_kind(cfg, d), "other")
            self.assertEqual(updates.install_kind(sbc_config(user_install=user, app_root=user)), "user")


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp(dir=_TMP)
        self.runs = []
        self.verifies = []

    def tearDown(self):
        shutil.rmtree(self.work, True)

    def fake_get(self, tar, sha=None):
        sha = sha if sha is not None else hashlib.sha256(tar).hexdigest()
        files = {"tar.gz": tar, "sha256": f"{sha}  SbAe9-SBC-99.0.0.tar.gz\n".encode(),
                 "sig": b"-----BEGIN SSH SIGNATURE-----\ntest\n-----END SSH SIGNATURE-----\n"}
        return lambda url, limit=0: files[url.rsplit(".", 1)[-1] if url.endswith((".sha256", ".sig"))
                                          else "tar.gz"]

    def fake_run(self, code=0, out="Installed build.\n", err="", sig_ok=True):
        def run(cmd, **kw):
            if cmd[0].endswith("ssh-keygen"):
                self.verifies.append((cmd, kw.get("stdin").read()))
                return subprocess.CompletedProcess(cmd, 0 if sig_ok else 255, "", "")
            self.runs.append((cmd, kw.get("cwd")))
            return subprocess.CompletedProcess(cmd, code, out, err)
        return run

    def install(self, tar, sha=None, code=0, err="", sig_ok=True, r=None, cfg=None):
        return updates.install(r or release(cfg=cfg), cfg or CFG, get=self.fake_get(tar, sha),
                               run=self.fake_run(code, err=err, sig_ok=sig_ok), work_dir=self.work)

    def test_refuses_an_older_or_the_same_release(self):   # kit 0.8.3
        for v in ("0.26.1", RUNNING):
            with self.assertRaises(updates.UpdateError):
                self.install(tarball(version=v), r=release(version=v))

    def test_installs_a_matching_download(self):
        tar = tarball()
        out = self.install(tar)
        self.assertIn("Installed", out)
        (cmd, cwd), = self.runs
        self.assertEqual(cmd[0], "sh")
        self.assertTrue(cmd[1].endswith("SbAe9-SBC-99.0.0/install.sh"))
        self.assertEqual(os.listdir(self.work), [])      # cleaned up
        (vcmd, signed), = self.verifies                  # the tarball itself was checked
        self.assertEqual(signed, tar)
        self.assertEqual(vcmd[1:3], ["-Y", "verify"])
        self.assertEqual(vcmd[vcmd.index("-f") + 1], SIGNERS)
        self.assertEqual(vcmd[vcmd.index("-I") + 1], "sbae9-sbc-release")
        self.assertEqual(vcmd[vcmd.index("-n") + 1], "sbae9-sbc-release")

    def test_another_apps_key_and_package(self):
        """AudioMon's config verifies with its own key and reads audiomon/__init__.py."""
        am = sbc_config(repo="3xHelix/SbAe9-AudioMon", app_id="sbae9-audiomon", package="audiomon")
        self.install(tarball(cfg=am), cfg=am)
        (vcmd, _), = self.verifies
        self.assertEqual(vcmd[vcmd.index("-I") + 1], "sbae9-audiomon-release")
        self.assertEqual(vcmd[vcmd.index("-n") + 1], "sbae9-audiomon-release")
        (cmd, _), = self.runs
        self.assertTrue(cmd[1].endswith("SbAe9-AudioMon-99.0.0/install.sh"))

    def test_bad_signature_not_installed(self):
        with self.assertRaisesRegex(updates.UpdateError, "signature"):
            self.install(tarball(), sig_ok=False)
        self.assertEqual(self.runs, [])
        self.assertEqual(os.listdir(self.work), [])

    def test_unsigned_release_not_installed(self):
        with self.assertRaisesRegex(updates.UpdateError, "isn't signed"):
            self.install(tarball(), r=release(signed=False))
        self.assertEqual(self.runs + self.verifies, [])

    def test_no_release_key_not_installed(self):
        cfg = dataclasses.replace(CFG, signers_file=os.path.join(self.work, "none"))
        with self.assertRaisesRegex(updates.UpdateError, "no release key"):
            self.install(tarball(), cfg=cfg)
        self.assertEqual(self.runs + self.verifies, [])

    def test_no_ssh_keygen_not_installed(self):
        with mock.patch.object(updates.shutil, "which", lambda n: None):
            with self.assertRaisesRegex(updates.UpdateError, "ssh-keygen"):
                self.install(tarball())
        self.assertEqual(self.runs, [])

    def test_checksum_checked_before_the_signature(self):
        with self.assertRaisesRegex(updates.UpdateError, "checksum"):
            self.install(tarball(), sha="0" * 64)
        self.assertEqual(self.verifies, [])

    def test_checksum_mismatch_not_installed(self):
        with self.assertRaisesRegex(updates.UpdateError, "checksum"):
            self.install(tarball(), sha="0" * 64)
        self.assertEqual(self.runs, [])
        self.assertEqual(os.listdir(self.work), [])

    def test_wrong_version_inside_not_installed(self):
        with self.assertRaisesRegex(updates.UpdateError, "isn't the release"):
            self.install(tarball(inner_version="1.0.0"))
        self.assertEqual(self.runs, [])

    def test_no_installer_not_installed(self):
        with self.assertRaises(updates.UpdateError):
            self.install(tarball(installer=False))
        self.assertEqual(self.runs, [])

    def test_installer_failure_reported(self):
        with self.assertRaisesRegex(updates.UpdateError, "boom"):
            self.install(tarball(), code=1, err="line\nboom\n")

    def test_no_download(self):
        r = release(host="https://example.com/")
        with self.assertRaises(updates.UpdateError):
            updates.install(r, CFG, get=self.fake_get(b""), run=self.fake_run(), work_dir=self.work)


class UpdaterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtCore import QCoreApplication
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.fetches = 0
        self.answer = release()
        self.settings = {"update_check": None, "update_last": 0, "update_skip": ""}
        self.installs = []
        self.updater = updates.Updater(CFG, self.settings, fetch=self.fetch, threaded=False,
                                       do_install=lambda r: self.installs.append(r.version) or "Installed.")

    def fetch(self):
        self.fetches += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def test_never_online_before_a_yes(self):
        self.assertFalse(self.updater.asked)
        self.assertFalse(self.updater.check(manual=True))
        self.updater.maybe_check()
        self.updater.set_enabled(False)
        self.assertTrue(self.updater.asked)
        self.assertFalse(self.updater.check(manual=True))
        self.assertEqual(self.fetches, 0)

    def test_yes_checks_then_daily(self):
        seen = []
        self.updater.checked.connect(lambda r, manual: seen.append((r.version, manual)))
        self.updater.set_enabled(True)
        self.assertEqual(self.fetches, 1)
        self.assertEqual(seen, [("99.0.0", False)])
        self.updater.maybe_check()                  # not a day yet
        self.assertEqual(self.fetches, 1)
        self.settings["update_last"] = time.time() - updates.DAY - 1
        self.updater.maybe_check()
        self.assertEqual(self.fetches, 2)
        self.assertEqual(self.updater.available().version, "99.0.0")

    def test_failure_kept_and_reported(self):
        self.answer = updates.UpdateError("Couldn't reach GitHub (offline).")
        errors = []
        self.updater.failed.connect(lambda m, manual: errors.append(m))
        self.updater.set_enabled(True)
        self.assertEqual(errors, ["Couldn't reach GitHub (offline)."])
        self.assertEqual(self.updater.error, "Couldn't reach GitHub (offline).")
        self.assertFalse(self.updater.busy)

    def test_unexpected_failure_kept(self):
        self.answer = RuntimeError("bug")
        self.updater.set_enabled(True)
        self.assertEqual(self.updater.error, "The check failed (bug).")

    def test_skip(self):
        r = release()
        self.assertTrue(self.updater.offer(r, False))
        self.updater.skip("99.0.0")
        self.assertFalse(self.updater.offer(r, False))
        self.assertTrue(self.updater.offer(r, True))           # asked for: shown anyway
        self.assertTrue(self.updater.offer(release("99.0.1"), False))
        self.assertFalse(self.updater.offer(release(RUNNING), True))

    def test_install(self):
        results = []
        self.updater.installed.connect(lambda ok, m: results.append((ok, m)))
        self.updater.install(release())
        self.assertEqual(self.installs, ["99.0.0"])
        self.assertEqual(results, [(True, "Installed.")])
        self.assertFalse(self.updater.installing)

        def boom(r):
            raise updates.UpdateError("The download doesn't match its checksum, so it wasn't installed.")
        self.updater._install = boom
        self.updater.install(release())
        self.assertFalse(results[-1][0])
        self.assertIn("checksum", results[-1][1])

    def test_default_hooks_use_the_config(self):
        u = updates.Updater(CFG, self.settings, threaded=False)
        with mock.patch.object(updates, "fetch_latest", lambda cfg: ("fetched", cfg)), \
                mock.patch.object(updates, "install", lambda r, cfg: ("installed", r, cfg)):
            self.assertEqual(u._fetch(), ("fetched", CFG))
            self.assertEqual(u._install("r"), ("installed", "r", CFG))

    def test_start_sweeps_the_cache(self):
        cache = os.path.join(_TMP, "start-cache")
        old = os.path.join(cache, "update-old")
        os.makedirs(old)
        t = time.time() - 2 * updates.DAY
        os.utime(old, (t, t))
        u = updates.Updater(sbc_config(cache=cache), self.settings, threaded=False)
        u.start(delay_ms=60000)
        u._timer.stop()
        self.assertFalse(os.path.exists(old))


if __name__ == "__main__":
    unittest.main()
