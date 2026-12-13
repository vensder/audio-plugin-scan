import contextlib
import io
import os
import re
import tarfile
import tempfile
import unittest
from unittest import mock

from audioplug.cli import plugin_helper as h


def entry(name):
    for e in h.CATALOG:
        if re.search(e["match"], name, re.I):
            return e
    return None


class TalTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(entry("tal-vocoder")["title"], "TAL-Vocoder")
        self.assertEqual(entry("TAL-Vocoder-2")["title"], "TAL-Vocoder")
        self.assertEqual(entry("TAL-J-8")["title"], "TAL-J-8")
        self.assertEqual(entry("TAL-J-8X")["title"], "TAL-J-8X")
        self.assertEqual(entry("TAL-BassLine")["title"], "TAL-BassLine")
        self.assertEqual(entry("TAL-BassLine-101")["title"],
                         "TAL-BassLine-101")
        self.assertEqual(entry("TAL-Flanger")["title"], "TAL-Effects")
        self.assertEqual(entry("TAL-Other")["title"], "TAL")

    def test_zip_plan(self):
        e = entry("TAL-NoiseMaker")
        p = h.resolve_entry(e, {"name": "TAL-NoiseMaker"}, None)
        self.assertEqual(p["how"], "copy")
        self.assertTrue(p["url"].endswith("TAL-NoiseMaker_64_linux.zip"))
        self.assertEqual(e["status"], "free")

    def test_list_free(self):
        out = io.StringIO()
        with mock.patch.object(h, "gh_release", side_effect=OSError), \
                contextlib.redirect_stdout(out):
            h.main(["list", "TAL", "--free"])
        text = out.getvalue()
        self.assertIn("TAL-Vocoder", text)
        self.assertIn("free, deprecated", text)
        self.assertNotIn("TAL-J-8", text)
        self.assertNotIn("Dexed", text)


class SwtdTest(unittest.TestCase):
    def test_names(self):
        for name, title in (("DURST", "DURST"), ("PROBLEM 6", "PROBLEM 6"),
                            ("PROBLEM6", "PROBLEM 6"),
                            ("UNFASSBAR-M", "UNFASSBAR-M"),
                            ("UNFASSBAR M", "UNFASSBAR-M"),
                            ("HERZRASEN", "HERZRASEN"),
                            ("MF FRANZB\u00c4R", "MF FRANZBAER"),
                            ("S\u00dcDPOL 1A", "SUEDPOL 1A"),
                            ("T000R!", "T000R"),
                            ("DRUMFRUIT", "DRUMFRUIT INSECT")):
            self.assertEqual(entry(name)["title"], title, name)
        self.assertIsNone(entry("PROBLEM 12X"))
        self.assertEqual(entry("PROBLEM 12")["title"], "PROBLEM 12")

    def test_github_plan(self):
        rel = {"tag_name": "v2.5.12", "assets": [
            {"name": "DURST-2.5.12-macOS.zip", "browser_download_url": "m"},
            {"name": "DURST-2.5.12-Linux.tar.gz",
             "browser_download_url": "l"}]}
        with mock.patch.object(h, "gh_release", return_value=rel) as g:
            p = h.resolve_entry(entry("DURST"), {"name": "DURST"}, None)
        g.assert_called_with("swtdr34mz-afk/HYDRATE", False, None)
        self.assertEqual((p["how"], p["url"]), ("copy", "l"))

    def test_no_linux_build_gives_page(self):
        rel = {"tag_name": "v1", "assets": [
            {"name": "CRUISE-1-Windows.zip", "browser_download_url": "w"}]}
        with mock.patch.object(h, "gh_release", return_value=rel):
            p = h.resolve_entry(entry("CRUISE"), {"name": "CRUISE"}, None)
        self.assertEqual((p["how"], p["url"]), ("page", h.SWTD_SITE))

    def test_install_standalone(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "src", "PROBLEM6-Linux")
            for d in ("PROBLEM 6.lv2", "PROBLEM 6.vst3/Contents/x86_64-linux"):
                os.makedirs(os.path.join(src, d))
            files = {"PROBLEM 6": b"\x7fELFapp", "README.md": b"hi",
                     "PROBLEM 6.clap": b"\x7fELFclap",
                     "PROBLEM 6.lv2/libPROBLEM 6.so": b"\x7fELFso",
                     "PROBLEM 6.vst3/Contents/x86_64-linux/PROBLEM 6.so":
                         b"\x7fELFso"}
            for f, data in files.items():
                with open(os.path.join(src, f), "wb") as fh:
                    fh.write(data)
                os.chmod(os.path.join(src, f), 0o755)
            arc = os.path.join(tmp, "PROBLEM6-1.9.5-Linux.tar.gz")
            with tarfile.open(arc, "w:gz") as tf:
                tf.add(src, "PROBLEM6-Linux")
            home = os.path.join(tmp, "home")
            os.makedirs(home)
            plan = {"how": "copy", "url": "x"}
            with mock.patch.dict(os.environ, {"HOME": home}), \
                    mock.patch.object(h, "download", return_value=arc), \
                    mock.patch.object(h, "cache_path", lambda n: os.path.join(
                        tmp, "cache", n)), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(h.install(plan, True, "~/bin"))
            have = sorted(os.listdir(home))
            self.assertEqual(have, [".clap", ".lv2", ".vst3", "bin"])
            self.assertEqual(os.listdir(os.path.join(home, "bin")),
                             ["PROBLEM-6"])
            self.assertTrue(os.access(os.path.join(home, "bin", "PROBLEM-6"),
                                      os.X_OK))

    def test_standalone_for_installed_plugin(self):
        host = mock.Mock(any_names={"solarium23a": {"vst3"}})
        plan = {"title": "SOLARIUM-23A", "how": "copy", "version": "v1",
                "url": "u", "status": "free"}
        calls = []
        out = io.StringIO()
        with mock.patch.object(h, "live_host", return_value=host), \
                mock.patch.object(h, "resolve", return_value=dict(plan)), \
                mock.patch.object(h, "install", lambda p, y, b:
                                  calls.append((p.get("apps_only"), b))), \
                contextlib.redirect_stdout(out):
            h.main(["find", "SOLARIUM-23A", "-s"])
        self.assertEqual(calls, [(True, "~/bin")])
        self.assertIn("installed; standalone app from", out.getvalue())
        # Without -s an installed plugin is left alone.
        out = io.StringIO()
        with mock.patch.object(h, "live_host", return_value=host), \
                contextlib.redirect_stdout(out):
            h.main(["find", "SOLARIUM-23A"])
        self.assertIn("No missing plugins", out.getvalue())

    def test_list(self):
        out = io.StringIO()
        rel = {"tag_name": "v2.5.12"}
        tmp = tempfile.mkdtemp()
        with mock.patch.object(h, "installed_names", return_value={"DURST"}), \
                mock.patch.object(h, "gh_release", return_value=rel), \
                mock.patch.object(h.common, "RESULTS_DIR", tmp), \
                contextlib.redirect_stdout(out):
            h.main(["list", "swtd"])
        text = out.getvalue()
        with open(os.path.join(tmp, "swtdr34mz.txt")) as fh:
            saved = fh.read()
        self.assertRegex(saved, r"\nDURST +vst3,lv2,clap \(synth\) +2\.5\.12 +free")
        self.assertNotIn("(i)", saved)
        self.assertRegex(text, r"\nDURST\(i\) +vst3,lv2,clap \(synth\) +2\.5\.12 +free")
        self.assertIn("DURST(i)", text)
        self.assertIn("swtdr34mz-afk/HERZRASEN", text)
        self.assertNotIn("TAL", text)


class NameInstalledTest(unittest.TestCase):
    def test_catalog_title(self):
        host = mock.Mock(any_names={"dragonflyhallreverb": {"lv2"}},
                         data={"plugins": [{"name": "DragonflyHallReverb"}]})
        self.assertTrue(h.name_installed("Dragonfly Reverb", host))
        self.assertTrue(h.name_installed("DragonflyHallReverb", host))
        self.assertFalse(h.name_installed("Dexed", host))


class RemoveTest(unittest.TestCase):
    def test_remove(self):
        tmp = os.path.realpath(tempfile.mkdtemp())
        home, sysd = os.path.join(tmp, "home"), os.path.join(tmp, "usr")
        data = os.path.join(home, ".u-he", "ZebraCM")
        vst3 = os.path.join(home, ".vst3", "u-he")
        clap = os.path.join(home, ".clap", "u-he")
        for d in (data, vst3, clap, sysd):
            os.makedirs(d)
        with open(os.path.join(data, "ZebraCM.64.so"), "w") as fh:
            fh.write("x")
        os.makedirs(os.path.join(vst3, "ZebraCM.vst3", "Contents"))
        os.symlink(os.path.join(data, "ZebraCM.64.so"),
                   os.path.join(clap, "ZebraCM.clap"))
        sys_clap = os.path.join(sysd, "Other.clap")
        open(sys_clap, "w").close()
        link = os.path.join(home, ".clap", "Other.clap")
        os.symlink(sys_clap, link)
        plugins = [
            {"format": "vst3", "name": "ZebraCM",
             "path": os.path.join(vst3, "ZebraCM.vst3")},
            {"format": "clap", "name": "ZebraCM",
             "path": os.path.join(clap, "ZebraCM.clap")},
            {"format": "clap", "name": "Other", "path": link,
             "links": [sys_clap]},
            {"format": "clap", "name": "Keep", "path": "/x/Keep.clap"}]
        host = mock.Mock(data={"plugins": plugins})
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"HOME": home}), \
                mock.patch.object(h, "live_host", return_value=host), \
                contextlib.redirect_stdout(out):
            self.assertEqual(h.main(["remove", "zebracm", "other",
                                     "nope", "-y"]), 0)
        text = out.getvalue()
        self.assertFalse(os.path.exists(os.path.join(vst3, "ZebraCM.vst3")))
        self.assertFalse(os.path.lexists(os.path.join(clap, "ZebraCM.clap")))
        self.assertFalse(os.path.lexists(link))
        self.assertTrue(os.path.exists(sys_clap))   # target kept
        self.assertTrue(os.path.exists(data))
        self.assertIn("nope: not installed here", text)
        self.assertIn("system, not removed", text)
        self.assertIn("kept %s" % data, text)


if __name__ == "__main__":
    unittest.main()


class VitaliumTest(unittest.TestCase):
    def plan(self, name, pm, available):
        with mock.patch.object(h, "pkg_manager", return_value=pm), \
                mock.patch.object(h, "pkg_provides", return_value=None), \
                mock.patch.object(h, "uhe_lookup", return_value=None), \
                mock.patch.object(h, "pkg_available",
                                  return_value=available):
            return h.resolve({"name": name, "format": "?", "key": name})

    def test_package(self):
        p = self.plan("Vitalium", "dnf", True)
        self.assertEqual((p["how"], p["package"]), ("dnf", "vitalium"))

    def test_no_package_gives_page_with_hint(self):
        p = self.plan("VitaliumFX", None, False)
        self.assertEqual(p["title"], "Vitalium")
        self.assertEqual(p["how"], "page")
        self.assertIn("ycollet/audinux", p["hint"])

    def test_vital_points_to_vitalium(self):
        p = self.plan("Vital", "apt", True)
        self.assertEqual(p["url"], "https://account.vital.audio/")
        self.assertIn("find Vitalium", p["hint"])


class VitalZipTest(unittest.TestCase):
    def test_install_from_downloaded_zip(self):
        with tempfile.TemporaryDirectory() as home:
            zpath = os.path.join(home, "Downloads", "VitalInstaller.zip")
            os.makedirs(os.path.dirname(zpath))
            import zipfile
            with zipfile.ZipFile(zpath, "w") as z:
                for name, data in (
                        ("VitalInstaller/bin/Vital", b"\x7fELFapp"),
                        ("VitalInstaller/lib/vst/Vital.so", b"\x7fELF2"),
                        ("VitalInstaller/lib/vst3/Vital.vst3/Contents/"
                         "x86_64-linux/Vital.so", b"\x7fELF3"),
                        ("VitalInstaller/lib/clap/Vital.clap", b"\x7fELFc")):
                    info = zipfile.ZipInfo(name)
                    info.external_attr = 0o755 << 16
                    z.writestr(info, data)
            plan = h.resolve_entry(entry("Vital"), {"name": "Vital"}, None)
            with mock.patch.dict(os.environ, {"HOME": home,
                                              "XDG_CACHE_HOME": home}), \
                    mock.patch.object(h, "cache_path", lambda n:
                                      os.path.join(home, "cache", n)), \
                    mock.patch("builtins.input", return_value=""), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(h.install(plan, False, "~/bin"))
            for rel in (".vst/Vital.so", ".clap/Vital.clap", "bin/Vital",
                        ".vst3/Vital.vst3/Contents/x86_64-linux/Vital.so"):
                self.assertTrue(os.path.isfile(os.path.join(home, rel)), rel)

    def test_skip_without_zip(self):
        with tempfile.TemporaryDirectory() as home:
            plan = h.resolve_entry(entry("Vital"), {"name": "Vital"}, None)
            with mock.patch.dict(os.environ, {"HOME": home}), \
                    mock.patch("builtins.input", return_value=""), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(h.install(plan, False))


class UsualSuspectsTest(unittest.TestCase):
    REL = {"tag_name": "2.2.30", "assets": [
        {"name": n, "browser_download_url": n} for n in (
            "TheUsualSuspects-NodalRed2x-VST3-2.2.30-Linux_x86_64.zip",
            "TheUsualSuspects-OsirusFX-LV2-2.2.30-Linux_x86_64.zip",
            "TheUsualSuspects-Osirus-LV2-2.2.30-Linux_x86_64.zip",
            "TheUsualSuspects-88emuPlayer-CLAPHeadless-2.2.30"
            "-Linux_x86_64.zip")]}

    def test_one_entry_per_device(self):
        self.assertEqual(entry("OsirusFX")["title"], "Osirus")
        self.assertEqual(entry("NodalRed2x")["title"], "Nodal Red 2x")
        self.assertEqual(entry("JE8086")["title"], "JE-8086")
        self.assertEqual(entry("Triplex-X-330")["title"], "Triplex-X-330")

    def test_zip_by_name(self):
        with mock.patch.object(h, "gh_release", return_value=self.REL):
            for name, fmt, want in (
                    ("Nodal Red 2x", "?", "NodalRed2x-VST3"),
                    ("Osirus", "lv2", "Osirus-LV2"),
                    ("OsirusFX", "lv2", "OsirusFX-LV2"),
                    ("88emu", "?", "88emuPlayer")):
                p = h.resolve_entry(entry(name),
                                    {"name": name, "format": fmt}, None)
                self.assertIn(want, p["url"])


class LemusTest(unittest.TestCase):
    PAGES = [
        [{"tag_name": "ro-mono-303-v0.3.1", "assets": []},
         {"tag_name": "al-fx-quadgt-v0.1.4", "assets": []},
         {"tag_name": "mo-mono-mmd-v0.1.0", "assets": [
             {"name": "mo-mono-mmd-0.1.0-windows.zip",
              "browser_download_url": "w"},
             {"name": "mo-mono-mmd-0.1.0-linux.tar.gz",
              "browser_download_url": "l"}]}] + [
            {"tag_name": "ro-mono-303-v0.0.%d" % i, "assets": []}
            for i in range(97)],
        [{"tag_name": "al-fx-quad-v0.1.1", "assets": []},
         {"tag_name": "al-fx-quad2-v0.1.0", "assets": []}],
    ]

    def setUp(self):
        h._GH_PAGES.clear()
        self.urls = []

        def fetch(url, name, refresh=False):
            self.urls.append(url)
            page = int(url.rsplit("=", 1)[1])
            return __import__("json").dumps(self.PAGES[page - 1]).encode()
        p = mock.patch.object(h, "fetch_cached", fetch)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(h._GH_PAGES.clear)

    def test_names(self):
        self.assertEqual(entry("mo-mono-mmd")["title"], "mo-mono-mmd")
        self.assertEqual(entry("mo mono mmd")["title"], "mo-mono-mmd")
        self.assertEqual(entry("al-fx-quad")["title"], "al-fx-quad")
        self.assertEqual(entry("al-fx-quad2")["title"], "al-fx-quad2")
        self.assertEqual(entry("al-drums-16b")["title"], "al-drums-16b")

    def test_release_by_tag_series(self):
        p = h.resolve_entry(entry("mo-mono-mmd"), {"name": "mo-mono-mmd"},
                            None)
        self.assertEqual((p["how"], p["url"], p["version"]),
                         ("copy", "l", "mo-mono-mmd-v0.1.0"))
        # al-fx-quad is on page 2 and must not take al-fx-quadgt
        rel = h.gh_release(h.LEMUS_REPO, tag=r"^al-fx-quad-v\d")
        self.assertEqual(rel["tag_name"], "al-fx-quad-v0.1.1")
        self.assertEqual(len(self.urls), 2)  # pages fetched once

    def test_list_versions(self):
        es = [entry(n) for n in ("mo-mono-mmd", "ro-mono-303", "al-fx-quad2",
                                 "ko-digital-1")]
        self.assertEqual(h.latest_versions(es), {
            "mo-mono-mmd": "0.1.0", "ro-mono-303": "0.3.1",
            "al-fx-quad2": "0.1.0", "ko-digital-1": "?"})
