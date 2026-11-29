import contextlib
import io
import re
import unittest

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
        with contextlib.redirect_stdout(out):
            h.main(["list", "TAL", "--free"])
        text = out.getvalue()
        self.assertIn("TAL-Vocoder", text)
        self.assertIn("free, deprecated", text)
        self.assertNotIn("TAL-J-8", text)
        self.assertNotIn("Dexed", text)


if __name__ == "__main__":
    unittest.main()
