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
        g.assert_called_with("swtdr34mz-afk/HYDRATE", False)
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


if __name__ == "__main__":
    unittest.main()
