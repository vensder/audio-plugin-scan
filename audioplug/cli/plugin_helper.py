"""plugin-helper - find and install missing VST2 / VST3 / CLAP / LV2 plugins.

Usage:
    plugin-helper find ITEM [...] [--install] [--standalone [DIR]] [--yes]
                       [--refresh]
    plugin-helper list [VENDOR] [--free]
    plugin-helper remove NAME [...] [--yes]

ITEM is a .RPP / .mmp / .mmpz project, a directory with projects, or a
plugin name such as "TyrellN6". Projects are checked against this machine
(a live scan, like "plugin-scan check"); every plugin that is missing is
looked up in a small built-in catalog of install sources:

  u-he     the latest Linux build listed on u-he.com/products, unpacked and
           its own install.sh run (installs to your home, no sudo)
  github   the latest GitHub release: an .rpm / .deb is installed with
           dnf / apt (sudo, asked first); a .tar / .zip / .deb archive is
           unpacked and its plugin bundles copied to ~/.vst3, ~/.clap,
           ~/.lv2 and ~/.vst
  zip      a vendor's Linux zip (TAL), its bundles copied like an archive

--standalone (-s) installs and also copies the standalone programs in an
archive (e.g. the swtdr34mz or Lemus synths) to ~/bin, or to the DIR
given. For a plugin name that is installed already, only its program is copied.
  pkg      a distro package, installed with dnf or apt (sudo, asked first)
  page     no automatic download; the download page is printed. For
           Vital (needs a free account) --install then asks for the
           downloaded zip (newest ~/Downloads/Vital*.zip is offered) and
           copies it like an archive; -s also copies its app to ~/bin

"list VENDOR [--free]" shows one vendor's plugins (e.g. TAL, u-he) with
formats, latest version (GitHub release or u-he build) and price
(free / paid / free, deprecated). Without --free the table is also saved,
without the installed marks, to scan-results/VENDOR.txt (catalog.txt for
the whole list), so version changes show up in git diff.

Without --install it only prints what it would do. After installing, the
plugins are scanned again and the result is shown.

"remove NAME" deletes that plugin in every format (VST2, VST3, CLAP, LV2,
...) from the plugin dirs in your home, after asking. A symlink is removed,
not what it points to. Plugins in system dirs are only listed (they belong
to a package). Standalone programs in ~/bin are left alone.

Downloads are cached in ~/.cache/plugin-helper. Set GITHUB_TOKEN to raise
the GitHub API rate limit. Missing JSFX are left to reapack-helper.
"""

import argparse
import concurrent.futures
import glob
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import unicodedata
import urllib.error
import zipfile

from .. import common
from ..common import ask, fetch, has, write_atomic
from ..formats import norm_name
from ..hosts import live_host
from ..projects import find_projects, parse_project

UHE_INDEX = "https://u-he.com/products/"
UHE_PAGE = "https://u-he.com/products/"

# Where bundles from archives are copied (user-local, no sudo).
DEST = {".vst3": "~/.vst3", ".clap": "~/.clap", ".lv2": "~/.lv2",
        ".vst": "~/.vst"}

# --------------------------------------------------------------- catalog --
# match: regex tried against the plugin name (case-insensitive);
# vendor: optional regex tried against the vendor in the project, e.g.
# "LSP VST" in "VSTi: Multi-Sampler x12 Stereo (LSP VST)".
# Methods are tried in order; the first one usable on this system wins.
# Package names are checked with dnf / apt before anything is installed.
# A GitHub asset pattern may contain {name} (the plugin name) and {fmt}
# (VST2 / VST3 / CLAP / LV2, the missing format; VST3 for a bare name)
# for releases with one file per plugin and format.

VITALIUM_HINT = (
    "no package found; Fedora: sudo dnf copr enable ycollet/audinux,\n"
    "  then run this again. Elsewhere build DISTRHO-Ports with meson\n"
    "  (see its README) or use your distro's vitalium package.")

CATALOG = [
    {"title": "Surge XT", "match": r"^Surge XT",
     "methods": [
         {"type": "github", "repo": "surge-synthesizer/releases-xt",
          "rpm": r"^surge-xt-x86_64-.*\.rpm$",
          "deb": r"^surge-xt-linux-x64-.*\.deb$"},
         {"type": "pkg", "dnf": "surge-xt", "apt": "surge-xt"}]},
    {"title": "Dexed", "match": r"^Dexed$",
     "methods": [{"type": "github", "repo": "asb2m10/dexed",
                  "archive": r"-lnx\.zip$"}]},
    {"title": "Cardinal", "match": r"^Cardinal",
     "methods": [{"type": "github", "repo": "DISTRHO/Cardinal",
                  "archive": r"^Cardinal-linux-x86_64-.*\.tar\.gz$"}]},
    {"title": "Dragonfly Reverb", "match": r"^Dragonfly ?",
     "methods": [
         {"type": "pkg", "dnf": "dragonfly-reverb",
          "apt": "dragonfly-reverb"},
         {"type": "github", "repo": "michaelwillis/dragonfly-reverb",
          "archive": r"linux-x86_64\.tar\.xz$"}]},
    {"title": "OB-Xd", "match": r"^OB-?Xd",
     "methods": [{"type": "github", "repo": "reales/OB-Xd",
                  "deb": r"\.deb$", "archive": r"\.deb$"}]},
    {"title": "DPF-Plugins",
     "match": r"^(Kars|Nekobi|Ping ?Pong ?Pan|3 ?Band ?(EQ|Splitter)|"
              r"Amplitude ?Imposer|Cycle ?Shifter|Soul ?Force|MVerb|Glitch|"
              r"Ma(Bitcrush|Freeverb|Gigaverb))$",
     "methods": [
         {"type": "pkg", "dnf": "dpf-plugins", "apt": "dpf-plugins"},
         {"type": "github", "repo": "DISTRHO/DPF-Plugins",
          "archive": r"linux-x86_64\.tar\.xz$"}]},
    {"title": "Wolf Shaper", "match": r"^Wolf ?Shaper",
     "methods": [
         {"type": "pkg", "dnf": "wolf-shaper", "apt": "wolf-shaper"},
         {"type": "github", "repo": "wolf-plugins/wolf-shaper",
          "archive": r"linux-x64\.zip$"}]},
    {"title": "Monique", "match": r"^Monique",
     "methods": [{"type": "github",
                  "repo": "surge-synthesizer/monique-monosynth",
                  "archive": r"Linux\.zip$"}]},
    {"title": "JS80P", "match": r"^JS80P",
     # The VST3 bundle (js80p.vst3 folder, copied to ~/.vst3). AVX build;
     # on old CPUs use the sse2 zip from the release page instead.
     "methods": [{"type": "github", "repo": "attilammagyar/js80p",
                  "archive": r"^js80p-[\d_]+-avx-vst3_bundle\.zip$"}]},
    {"title": "Geonkick", "match": r"^Geonkick",
     "methods": [{"type": "pkg", "dnf": "geonkick", "apt": "geonkick"}]},
    {"title": "LSP Plugins", "match": r"^LSP ", "vendor": r"^LSP\b",
     # One .7z with every format; needs 7z or bsdtar to unpack.
     "methods": [{"type": "pkg", "dnf": "lsp-plugins",
                  "apt": "lsp-plugins"},
                 {"type": "github", "repo": "lsp-plugins/lsp-plugins",
                  "archive": r"-Linux-x86_64\.7z$"}]},
    {"title": "Speedrum Lite", "match": r"^Speedrum",
     "methods": [{"type": "page",
                  "url": "https://www.apisonic-audio.com/freeware.html"}]},
    {"title": "MT-PowerDrumKit", "match": r"^MT-?Power ?Drum",
     "methods": [{"type": "page",
                  "url": "https://www.powerdrumkit.com/download76187.php"}]},
    {"title": "x42 Plugins", "match": r"^x42",
     "methods": [{"type": "pkg", "dnf": "x42-plugins",
                  "apt": "x42-plugins"}]},
    {"title": "Calf", "match": r"^Calf ",
     "methods": [{"type": "pkg", "dnf": "calf", "apt": "calf-plugins"}]},
    {"title": "ZynAddSubFX", "match": r"^Zyn",
     "methods": [{"type": "pkg", "dnf": "zynaddsubfx",
                  "apt": "zynaddsubfx"}]},
    {"title": "ZAM Plugins", "match": r"^Zam",
     "methods": [{"type": "pkg", "dnf": "zam-plugins",
                  "apt": "zam-plugins"}]},
    {"title": "Vitalium", "match": r"^Vitalium",
     # Open-source Vital fork from DISTRHO-Ports. No Linux binaries on
     # GitHub (source releases only); packaged by some distros.
     "methods": [{"type": "pkg", "dnf": "vitalium", "apt": "vitalium"},
                 {"type": "page",
                  "url": "https://github.com/DISTRHO/DISTRHO-Ports",
                  "hint": VITALIUM_HINT}]},
    {"title": "Vital", "match": r"^Vital",
     # Needs a (free) account, so no direct download: --install asks for
     # the zip you downloaded (VitalInstaller.zip: bin/Vital, lib/vst,
     # lib/vst3, lib/clap) and copies it like any archive.
     "methods": [{"type": "page", "url": "https://account.vital.audio/",
                  "local": "Vital*.zip",
                  "hint": "log in (the free tier needs an account) and "
                          "download \"Linux (zip)\".\n"
                          "  Or the free open-source fork Vitalium (a "
                          "different plugin name):\n"
                          "  plugin-helper find Vitalium --install"}]},
    {"title": "Airwindows", "match": r"^Airwin",
     "methods": [{"type": "page",
                  "url": "https://www.airwindows.com/"}]},
]

# Maker and price of the entries above (shown by "list", used by
# "list VENDOR" and --free).
MAKER = {
    "Surge XT": "Surge Synth Team", "Monique": "Surge Synth Team",
    "Dexed": "Digital Suburban", "Cardinal": "DISTRHO",
    "DPF-Plugins": "DISTRHO", "Dragonfly Reverb": "Michael Willis",
    "OB-Xd": "discoDSP", "Wolf Shaper": "Wolf Plugins",
    "JS80P": "Attila M. Magyar", "Geonkick": "Iurie Nistor",
    "LSP Plugins": "LSP", "Speedrum Lite": "Apisonic Labs",
    "MT-PowerDrumKit": "MANDA AUDIO", "Calf": "Calf Studio Gear",
    "ZAM Plugins": "ZAMAudio", "Vital": "Vital Audio",
    "Vitalium": "DISTRHO",
}
STATUS = {"Vital": "free tier"}  # everything else above is free
# Linux formats of the entries above, shown by "list".
FORMATS = {
    "Surge XT": "vst3,clap,lv2", "Cardinal": "vst2,vst3,clap,lv2",
    "Dragonfly Reverb": "vst3,clap,lv2",
    "DPF-Plugins": "vst2,vst3,clap,lv2,ladspa,dssi",
    "Wolf Shaper": "vst2,vst3,clap,lv2", "JS80P": "vst2,vst3",
    "LSP Plugins": "vst2,vst3,clap,lv2,ladspa", "x42 Plugins": "lv2",
    "Calf": "lv2,ladspa", "ZynAddSubFX": "vst2,lv2,dssi",
    "ZAM Plugins": "vst2,vst3,clap,lv2,ladspa",
    "Vitalium": "vst3,lv2", "Vital": "vst2,vst3,clap",
}
# GitHub repo for the "version" column of entries installed from distro
# packages (the latest release, or the newest tag without releases).
UPSTREAM = {
    "ZAM Plugins": "zamaudio/zam-plugins", "x42 Plugins": "x42/x42-plugins",
    "Calf": "calf-studio-gear/calf", "ZynAddSubFX": "zynaddsubfx/zynaddsubfx",
    "Vitalium": "DISTRHO/DISTRHO-Ports",
}

# TAL (tal-software.com/products). Linux builds are one zip per plugin
# (VST2 .so, .vst3, .clap), copied to the home
# plugin dirs. Deprecated plugins have no Linux build.
TAL_DL = "https://tal-software.com/downloads/plugins/%s_64_linux.zip"
TAL_PAGE = "https://tal-software.com/products/%s"
F = "vst2,vst3,clap"
TAL = [
    # title, extra name regex, slug, zip name, formats, status
    ("TAL-Filter-2", "", "tal-filter", "TAL-Filter-2", F, "free"),
    ("TAL-Reverb-4", "", "tal-reverb-4", "TAL-Reverb-4", F, "free"),
    ("TAL-Chorus-LX", "", "tal-chorus-lx", "TAL-Chorus-LX", F, "free"),
    ("TAL-NoiseMaker", "", "tal-noisemaker", "TAL-NoiseMaker", F, "free"),
    ("TAL-Vocoder", "(-2)?", "tal-vocoder", "TAL-Vocoder-2", F, "free"),
    ("TAL-Bitcrusher", "", "tal-bitcrusher", "TAL-Bitcrusher", F, "free"),
    ("TAL-J-8X", "", "tal-j-8x", "TAL-J8X", F, "paid"),
    ("TAL-Pha", "", "tal-pha", "TAL-Pha", F, "paid"),
    ("TAL-J-8", "", "tal-j-8", "TAL-J-8", F, "paid"),
    ("TAL-U-NO-LX", "(-V2)?", "tal-u-no-lx", "TAL-U-NO-LX-V2", F, "paid"),
    ("TAL-BassLine-101", "", "tal-bassline-101", "TAL-BassLine-101", F, "paid"),
    ("TAL-Drum", "", "tal-drum", "TAL-Drum", F, "paid"),
    ("TAL-Sampler", "", "tal-sampler", "TAL-Sampler", F, "paid"),
    ("TAL-Mod", "", "tal-mod", "TAL-Mod", F, "paid"),
    ("TAL-EQ", "", "tal-eq", "TAL-EQ", F, "paid"),
    ("TAL-G-Verb", "", "tal-g-verb", "TAL-G-Verb", F, "paid"),
    ("TAL-Dub-X", "", "tal-dub-x", "TAL-Dub-X", F, "paid"),
    ("TAL-DAC", "", "tal-dac", "TAL-DAC", F, "paid"),
    ("TAL-Elek7ro", "(-II)?", "tal-elek7ro", "", "", "free, deprecated"),
    ("TAL-BassLine", "", "tal-bassline", "", "", "free, deprecated"),
    ("TAL-Dub", "(-?[23])?", "tal-dub", "", "", "free, deprecated"),
    ("TAL-Effects", "|^TAL[- ]?(Flanger|USE|Tube)$", "tal-effects", "", "",
     "free, deprecated"),
    ("TAL-U-NO-62", "", "tal-u-no-62", "", "", "free, deprecated"),
]


def _tal_entries():
    out = []
    for title, extra, slug, zipname, fmts, status in TAL:
        rx = "^" + re.escape(title).replace(r"\-", "[- ]?")
        if extra.startswith("|"):
            rx += "$" + extra
        else:
            rx += extra + "$"
        methods = []
        if zipname:
            methods.append({"type": "zip", "url": TAL_DL % zipname})
        methods.append({"type": "page", "url": TAL_PAGE % slug})
        out.append({"title": title, "match": rx, "maker": "TAL",
                    "formats": fmts or "no Linux build", "status": status,
                    "methods": methods})
    # Any other TAL plugin, also found by the vendor in the project
    # ("TAL-Togu Audio Line").
    out.append({"title": "TAL", "match": r"^TAL[- ]", "vendor": r"^TAL\b",
                "maker": "TAL", "methods": [{"type": "page",
                "url": "https://tal-software.com/products"}],
                "hidden": True})
    return out


# swtdr34mz (github.com/swtdr34mz-afk, swtdr34mz-afk.github.io): one repo
# per plugin, each release has NAME-VERSION-Linux.tar.gz with the
# .vst3 and .lv2, mostly .clap and often a standalone app. Synths and
# drums only. A release without a Linux file falls back to the site.
SWTD_SITE = "https://swtdr34mz-afk.github.io/"
SWTD = [
    # title, repo, kind
    ("DOPPELKOPF", "DOPPELKOPF", "synth"),
    ("FR4NKY", "FR4NKY", "synth"),
    ("MATRATZE", "Matratze", "synth"),
    ("PROBLEM 6", "PROBLEM-6-VST", "synth"),
    ("CRUISE", "CRUISE", "synth"),
    ("SOLARIUM-23A", "SOLARIUM-23A", "synth"),
    ("DROHNE", "DROHNE", "synth"),
    ("SUEDPOL 1A", "SUEDPOL-1A", "synth"),
    ("REEVES", "REEVES", "synth"),
    ("F1VE", "F1VE", "synth"),
    ("PIPAPO", "PIPAPO", "synth"),
    ("SCH1T", "GALA_SH-1T", "synth"),
    ("HOLYMOLY", "HOLYMOLY", "synth"),
    ("TREEGONE", "TREEGONE", "synth"),
    ("DURST", "HYDRATE", "synth"),
    ("HARTERMIST", "HARTERMIST", "synth"),
    ("KONSEQUENT 73", "Konsequent-37", "synth"),
    ("HERRIN", "ULIS-DMNA", "synth"),
    ("FIKH-ST", "FIKH-ST", "synth"),
    ("JEIN", "JD-NEIN", "synth"),
    ("DR34MLESS", "DR34MLESS", "synth"),
    ("SCHULTZ", "SCHULTZ", "synth"),
    ("PROBLEM 12", "PROBLEM-12", "synth"),
    ("UNFASSBAR-M", "UNFASSBAR-M", "synth"),
    ("SUPER GEMEIN", "SUPER-GEMEIN", "synth"),
    ("SUPERLOVA", "SUPERLOVA", "synth"),
    ("KIRRE", "KIRRE", "synth"),
    ("YR-1998", "YR-1998", "synth"),
    ("OASE", "OASE", "synth"),
    ("MF FRANZBAER", "MF-FRANZB-R", "drums"),
    ("COLLAPSE", "COLLAPSE-VST", "drums"),
    ("DRUMFRUIT INSECT", "DRUMFRUIT", "drums"),
    ("HEXENKESSEL", "HEXENKESSEL", "drums"),
    ("HD-0815", "HD-0815", "drums"),
    ("DAMPF", "DAMPF", "drums"),
    ("PILSNER-23", "PILSNER-23", "drums"),
    ("T000R", "T000R", "drums"),
    ("HERZRASEN", "HERZRASEN", "drums"),
]


def _swtd_rx(title):
    """'MF FRANZBAER' -> also 'MF FRANZBÄR', 'MF-FRANZBAR', 'MFFRANZBAER'."""
    rx = ""
    for word in re.split(r"[^A-Za-z0-9]+", title):
        word = re.escape(word)
        for a, u in (("AE", "\u00c4"), ("UE", "\u00dc"), ("OE", "\u00d6")):
            word = word.replace(a, "(%s|%s|%s)" % (a, u, a[0]))
        rx += ("[^A-Za-z0-9]*" if rx else "") + word
    return "^" + rx + "[^A-Za-z0-9]*$"


def _swtd_entries():
    out = []
    for title, repo, kind in SWTD:
        out.append({"title": title, "match": _swtd_rx(title),
                    "maker": "swtdr34mz", "status": "free",
                    "formats": "vst3,lv2,clap (%s)" % kind,
                    "methods": [{"type": "github",
                                 "repo": "swtdr34mz-afk/" + repo,
                                 "archive": r"-Linux\.(tar\.gz|tar\.xz|zip)$"},
                                {"type": "page", "url": SWTD_SITE}]})
    out[[t for t, _, _ in SWTD].index("DRUMFRUIT INSECT")]["match"] = (
        r"^DRUMFRUIT([^A-Za-z0-9]*INSECT)?[^A-Za-z0-9]*$")
    # Any other swtdr34mz plugin, found by the vendor in the project.
    out.append({"title": "swtdr34mz", "match": r"^$", "vendor": r"^swtd",
                "maker": "swtdr34mz", "status": "free", "hidden": True,
                "methods": [{"type": "page", "url": SWTD_SITE}]})
    return out


# The Usual Suspects (gearmulator, github.com/dsp56300/gearmulator): one
# zip per plugin and format in each release,
# TheUsualSuspects-<Asset>-<VST2|VST3|CLAP|LV2>-<ver>-Linux_x86_64.zip.
# Synths also come as an FX version (OsirusFX, ...). 88emu ships only a
# player (CLAP headless plugin and standalone app).
TUS_REPO = "dsp56300/gearmulator"
TUS_SITE = "https://theusualsuspects.io/"
TUS_ZIP = r"^TheUsualSuspects-{name}-{fmt}-[\d.]+-Linux_x86_64\.zip$"
TUS = [
    # title, name regex, emulated device; formats "" = all four
    ("Osirus", r"Osirus(FX)?", "Access Virus A/B/C"),
    ("OsTIrus", r"OsTIrus(FX)?", "Access Virus TI/TI2/Snow"),
    ("Vavra", r"Vavra(FX)?", "Waldorf microQ"),
    ("Xenia", r"Xenia(FX)?", "Waldorf Microwave II/XT"),
    ("Nodal Red 2x", r"Nodal ?Red ?2x", "Clavia Nord Lead/Rack 2x"),
    ("JE-8086", r"JE-?8086(FX)?", "Roland JP-8000"),
    ("88emu", r"88emu.*", "Roland MT-32, Sound Canvas"),
    ("Jade", r"Jade(FX)?", "Roland JD-990"),
    ("CandyVerb", r"Candy ?Verb", "Roland DEP-5"),
    ("DigiSpace", r"Digi ?Space", "Roland RE-3"),
    ("OL-3S", r"OL-?3S", "Roland SE-70"),
    ("Triplex-R-330", r"Triplex[- ]?R[- ]?330", "Roland SRV-330"),
    ("Triplex-D-330", r"Triplex[- ]?D[- ]?330", "Roland SDE-330"),
    ("Triplex-X-330", r"Triplex[- ]?X[- ]?330", "Roland SDX-330"),
]


def _tus_entries():
    out = []
    for title, rx, device in TUS:
        zip_rx, fmts = TUS_ZIP, "vst2,vst3,clap,lv2"
        if title == "88emu":
            zip_rx = (r"^TheUsualSuspects-88emuPlayer-CLAPHeadless-[\d.]+"
                      r"-Linux_x86_64\.zip$")
            fmts = "clap player"
        out.append({"title": title, "match": "^%s$" % rx,
                    "maker": "The Usual Suspects", "status": "free",
                    "formats": "%s (%s)" % (fmts, device),
                    "methods": [{"type": "github", "repo": TUS_REPO,
                                 "archive": zip_rx},
                                {"type": "page", "url": TUS_SITE}]})
    # Any other plugin of theirs, found by the vendor in the project.
    out.append({"title": "The Usual Suspects",
                "match": r"^The ?Usual ?Suspects$",
                "vendor": r"^The Usual Suspects$",
                "maker": "The Usual Suspects", "status": "free",
                "hidden": True,
                "methods": [{"type": "github", "repo": TUS_REPO,
                             "archive": TUS_ZIP},
                            {"type": "page", "url": TUS_SITE}]})
    return out


for _e in CATALOG:
    _e.setdefault("maker", MAKER.get(_e["title"], _e["title"]))
    _e.setdefault("status", STATUS.get(_e["title"], "free"))
    if _e["title"] in FORMATS:
        _e.setdefault("formats", FORMATS[_e["title"]])
    if _e["title"] in UPSTREAM:
        _e.setdefault("upstream", UPSTREAM[_e["title"]])
# Lemus (lemusdev.org/download, github.com/lemus-dev/lemus): emulations of
# vintage synths, drum machines and effects. One repo with a tag series
# per plugin (<name>-v<ver>); each Linux release is
# <name>-<ver>-linux.tar.gz with <name>.vst3, <name>.lv2 and the
# standalone app <name>. Plugins are named by the slug, vendor "Lemus".
# ROMs are not included (~/.config/Lemus/ROMs).
LEMUS_REPO = "lemus-dev/lemus"
LEMUS_SITE = "https://lemusdev.org/download"
LEMUS = [
    # name, kind, emulated device
    ("ro-mono-303", "synth", "Roland TB-303"),
    ("ro-mono-101", "synth", "Roland SH-101"),
    ("mo-mono-mmd", "synth", "Moog Minimoog Model D"),
    ("se-mono-p1", "synth", "Sequential Pro-One"),
    ("ko-mono-20", "synth", "Korg MS-20"),
    ("no-mono-bsr", "synth", "Novation Bass Station Rack"),
    ("ob-poly-xp", "synth", "Oberheim Xpander"),
    ("ob-poly-1000", "synth", "Oberheim Matrix-1000"),
    ("ac-digital-vc", "synth", "Access Virus C"),
    ("ko-digital-1", "synth", "Korg M1"),
    ("em-digital-p1", "synth", "E-mu Proteus/1 XR"),
    ("ro-drums-909", "drums", "Roland TR-909"),
    ("ro-drums-808", "drums", "Roland TR-808"),
    ("ro-drums-707", "drums", "Roland TR-707"),
    ("ro-drums-606", "drums", "Roland TR-606"),
    ("em-drums-d", "drums", "E-mu Drumulator"),
    ("em-drums-12", "drums", "E-mu SP-12 Turbo"),
    ("al-drums-16", "drums", "Alesis HR-16"),
    ("al-drums-16b", "drums", "Alesis HR-16:B"),
    ("al-fx-quad", "fx", "Alesis QuadraVerb"),
    ("al-fx-quad2", "fx", "Alesis QuadraVerb 2"),
    ("al-fx-quadgt", "fx", "Alesis QuadraVerb GT"),
    ("lx-fx-v", "fx", "Lexicon Vortex"),
    ("bb-exciter-362", "fx", "BBE 362 Sonic Maximizer"),
    ("al-comp-3630", "fx", "Alesis 3630 compressor"),
    ("pr-dist-r", "fx", "ProCo RAT distortion"),
    ("te-comp-2a", "fx", "Teletronix LA-2A"),
]


def _lemus_entries():
    out = []
    for name, kind, device in LEMUS:
        out.append({"title": name,
                    "match": "^%s$" % re.escape(name).replace(r"\-", "[- ]?"),
                    "maker": "Lemus", "status": "free",
                    "formats": "vst3,lv2,app (%s: %s)" % (kind, device),
                    "methods": [{"type": "github", "repo": LEMUS_REPO,
                                 "tag": r"^%s-v\d" % re.escape(name),
                                 "tags": name + "-v*",
                                 "archive": r"-linux\.tar\.gz$"},
                                {"type": "page", "url": LEMUS_SITE}]})
    # Any other Lemus plugin, found by the vendor in the project.
    out.append({"title": "Lemus", "match": r"^$", "vendor": r"^Lemus$",
                "maker": "Lemus", "status": "free", "hidden": True,
                "methods": [{"type": "page", "url": LEMUS_SITE}]})
    return out


CATALOG += (_tus_entries() + _tal_entries() + _swtd_entries()
            + _lemus_entries())

# Free u-he plugins (everything else from u-he is paid).
UHE_FREE = {"podolski", "tyrelln6", "zebralette", "zebralette3",
            "protoverb", "triplecheese"}


# ------------------------------------------------------------- download --

def cache_path(name):
    return common.cache_file(common.cache_dir("plugin-helper"), name)


def fetch_cached(url, name, refresh=False):
    """Small text documents (index pages, API answers), kept for a day."""
    return common.fetch_cached(url, common.cache_dir("plugin-helper"), name,
                               refresh)


def download(url):
    """Download a release file into the cache (once) and return its path."""
    path = cache_path(url.rsplit("/", 1)[-1])
    if not os.path.exists(path):
        print("  downloading %s" % url)
        write_atomic(path, fetch(url, timeout=600))
    else:
        print("  using cached %s" % path)
    return path


# ------------------------------------------------------------- sources --

def norm(name):
    s = unicodedata.normalize("NFKD", name)
    return re.sub(r"[^a-z0-9]+", "", s.encode("ascii", "ignore")
                  .decode().lower())


_UHE = None
_UHE_LINK = re.compile(r"https://dl\.u-he\.com/releases/"
                       r"[^\"'\s<>]+?_Linux\.(?:tar\.xz|zip)")


def uhe_version(url):
    """'.../TyrellN6_300_public_beta_16976_Linux.tar.xz' -> '3.0.0'"""
    parts = url.rsplit("/", 1)[-1].split("_")
    return ".".join(parts[1]) if parts[1:] and parts[1].isdigit() else "?"


def uhe_products(refresh=False):
    """Return {product: (version, url)} from the u-he products page."""
    global _UHE
    if _UHE is None:
        _UHE = {}
        try:
            html = fetch_cached(UHE_INDEX, "u-he-products.html",
                                refresh).decode("utf-8", "replace")
        except Exception as exc:
            print("warning: cannot read %s: %s" % (UHE_INDEX, exc),
                  file=sys.stderr)
            return _UHE
        for url in _UHE_LINK.findall(html):
            prod = norm(url.rsplit("/", 1)[-1].split("_")[0])
            _UHE.setdefault(prod, (uhe_version(url), url))
    return _UHE


def uhe_urls(prod, refresh=False):
    """Linux download links for a u-he product, best first.

    The products index links do not always exist (e.g. tyrelln6_300_...
    is 404 while the product page has TyrellN6_300_public_beta_...), so the
    product page is read first and the index link is the last resort.
    """
    out = []
    for i, page in enumerate(("https://u-he.com/products/plug-ins/%s/",
                              "https://u-he.com/products/%s/")):
        page %= prod
        try:
            html = fetch_cached(page, "u-he-%s-%d.html" % (prod, i),
                                refresh).decode("utf-8", "replace")
        except Exception:
            continue
        links = _UHE_LINK.findall(html)
        own = [u for u in links
               if norm(u.rsplit("/", 1)[-1].split("_")[0]) == prod]
        for u in own or links[:1]:
            if u not in out:
                out.append(u)
        if out:
            break
    idx = uhe_products(refresh).get(prod)
    if idx and idx[1] not in out:
        out.append(idx[1])
    return out


def uhe_lookup(name, refresh=False):
    """Match a plugin name such as 'TyrellN6', 'Hive' or 'Uhbik-A'."""
    prods = uhe_products(refresh)
    n = norm(name)
    if not n:
        return None
    if n in prods:
        return n
    for p in prods:  # 'Hive' -> hive2
        if p.startswith(n) and p[len(n):].isdigit():
            return p
    best = [p for p in prods if n.startswith(p) and len(p) >= 4]
    return max(best, key=len) if best else None  # 'Uhbik-A' -> uhbik


def pkg_manager():
    if has("dnf"):
        return "dnf"
    if has("apt-get"):
        return "apt"
    return None


def pkg_available(pm, name):
    if pm == "dnf":
        cmd = ["dnf", "-q", "info", name]
    else:
        cmd = ["apt-cache", "show", name]
    return subprocess.run(cmd, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def _ci_glob(text):
    return "".join("[%s%s]" % (c.lower(), c.upper()) if c.isalpha() else
                   ("[%s]" % c if c in "*?[]" else c) for c in text)


_RPM_NEVRA = re.compile(r"^(\S+?)-(?:\d+:)?[^-\s]+-[^-\s]+\.(\w+)\s+:")


def pkg_provides(pm, want):
    """Find the distro package that has the plugin file in the wanted format.

    Returns (package, path) or None. Only VST2 (.so) and VST3 (bundle)
    are looked up: their file name is what the project stores.
    """
    fmt, key = want["format"], want["key"]
    if fmt == "vst2":
        fname = key + ".so"
    elif fmt == "vst3":
        fname = key
    else:
        return None
    sub = "/vst3/" if fmt == "vst3" else "/vst"
    if pm == "dnf":
        r = subprocess.run(["dnf", "-q", "provides", "*/" + _ci_glob(fname)],
                           capture_output=True, text=True)
        pkgs, paths = [], []
        for line in r.stdout.splitlines():
            m = _RPM_NEVRA.match(line)
            if m and m.group(2) in ("x86_64", "noarch", platform.machine()):
                pkgs.append(m.group(1))
            elif line.strip().startswith("Filename") and pkgs:
                path = line.split(":", 1)[1].strip()
                if sub in path:
                    return pkgs[-1], path
        return None
    if pm == "apt" and has("apt-file"):
        r = subprocess.run(["apt-file", "search", "-i", "-x",
                            "/" + re.escape(fname) + "(/|$)"],
                           capture_output=True, text=True)
        for line in r.stdout.splitlines():
            pkg, _, path = line.partition(": ")
            if sub in path:
                return pkg, path
    return None


_GH_PAGES = {}
_GH_LOCK = threading.Lock()


def gh_release(repo, refresh=False, tag=None):
    """The latest release of repo. With tag (a regex), the newest release
    whose tag matches it, for repos with one tag series per plugin
    (Lemus: mo-mono-mmd-v0.1.0)."""
    if not tag:
        url = "https://api.github.com/repos/%s/releases/latest" % repo
        return json.loads(fetch_cached(url, "gh-" + repo.replace("/", "-")
                                       + ".json", refresh))
    for page in range(1, 6):
        key = (repo, page)
        with _GH_LOCK:  # list threads share the pages, fetched once
            if key not in _GH_PAGES:
                url = ("https://api.github.com/repos/%s/releases"
                       "?per_page=100&page=%d" % (repo, page))
                _GH_PAGES[key] = json.loads(fetch_cached(
                    url, "gh-%s-releases-%d.json"
                    % (repo.replace("/", "-"), page), refresh))
            rels = _GH_PAGES[key]
        for rel in rels:
            if not rel.get("draft") and re.search(tag, rel["tag_name"]):
                return rel
        if len(rels) < 100:
            break
    raise LookupError("no release tagged %s" % tag)


GH_FMT = {"vst2": "VST2", "vst3": "VST3", "clap": "CLAP", "lv2": "LV2"}


def gh_asset(rel, pattern, want=None):
    if not pattern:
        return None
    flags = 0
    if want and ("{name}" in pattern or "{fmt}" in pattern):
        # "Nodal Red 2x" / "JE-8086" also find NodalRed2x / JE8086.
        name = "-?".join(re.escape(c) for c in norm(want["name"]))
        pattern = (pattern.replace("{name}", name)
                   .replace("{fmt}", GH_FMT.get(want["format"], "VST3")))
        flags = re.I
    for a in rel.get("assets", []):
        if re.search(pattern, a["name"], flags):
            return a
    return None


def resolve(want, refresh=False):
    """Return a plan dict for a missing plugin, or None if unknown."""
    name = want["name"]
    vendor = want.get("vendor", "")
    if vendor.lower() == "u-he" or uhe_lookup(name, refresh):
        p = uhe_lookup(name, refresh)
        if p:
            urls = uhe_urls(p, refresh)
            return {"title": "u-he " + name, "how": "u-he",
                    "version": uhe_version(urls[0]), "url": urls[0],
                    "urls": urls}
        if vendor.lower() == "u-he":
            return {"title": name, "how": "page", "version": "",
                    "url": UHE_PAGE}
    pm = pkg_manager()
    if pm:
        hit = pkg_provides(pm, want)
        if hit:
            return {"title": hit[0], "how": pm, "version": "",
                    "package": hit[0], "path": hit[1]}
    for entry in CATALOG:
        if not (re.search(entry["match"], name, re.I)
                or (vendor and entry.get("vendor")
                    and re.search(entry["vendor"], vendor, re.I))):
            continue
        plan = resolve_entry(entry, want, pm, refresh)
        plan.setdefault("formats", entry.get("formats", ""))
        plan.setdefault("status", entry.get("status", ""))
        return plan
    return None


def resolve_entry(entry, want, pm, refresh=False):
    """Plan for one catalog entry: the first method usable here."""
    name = want["name"]
    notes = []
    for m in entry["methods"]:
        t = m["type"]
        if t == "page":
            return {"title": entry["title"], "how": "page",
                    "version": "", "url": m["url"],
                    "hint": m.get("hint", ""), "local": m.get("local")}
        if t == "zip":
            # A plain download link; loose .so files are VST2.
            return {"title": entry["title"], "how": "copy",
                    "version": "", "url": m["url"], "loose_so": True}
        if t == "pkg":
            pkg = m.get(pm) if pm else None
            if pkg and pkg_available(pm, pkg):
                return {"title": entry["title"], "how": pm,
                        "version": "", "package": pkg}
            if pkg:
                notes.append("%s has no package %s" % (pm, pkg))
        if t == "github":
            try:
                rel = gh_release(m["repo"], refresh, m.get("tag"))
            except Exception as exc:
                notes.append("%s: %s" % (m["repo"], exc))
                continue
            tag = rel.get("tag_name", "")
            for kind in ("rpm", "deb", "archive"):
                if kind == "rpm" and pm != "dnf":
                    continue
                if kind == "deb" and pm != "apt":
                    continue
                a = gh_asset(rel, m.get(kind), want)
                if a:
                    title = entry["title"]
                    if ("{name}" in (m.get(kind) or "")
                            and norm(name) != norm(title)):
                        title = "%s %s" % (title, name)
                    return {"title": title,
                            "how": kind if kind != "archive" else "copy",
                            "version": tag,
                            "url": a["browser_download_url"]}
            notes.append("%s %s: no Linux file" % (m["repo"], tag))
    return {"title": entry["title"], "how": "-", "version": "",
            "note": "; ".join(notes)}


# -------------------------------------------------------------- install --

def safe_extract(archive, dest):
    """Unpack a .tar.* / .zip / .deb / .7z into dest, refusing paths
    outside it."""
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    low = archive.lower()
    root = os.path.realpath(dest)
    if low.endswith(".7z"):
        # No 7z in the standard library: use 7z / 7za or bsdtar (both
        # refuse paths outside dest).
        for cmd in (["7z", "x", "-y", "-o" + dest, archive],
                    ["7za", "x", "-y", "-o" + dest, archive],
                    ["bsdtar", "-xf", archive, "-C", dest]):
            if has(cmd[0]):
                if subprocess.run(cmd, stdout=subprocess.DEVNULL).returncode:
                    raise ValueError("%s failed on %s" % (cmd[0], archive))
                return
        raise ValueError("need 7z (p7zip) or bsdtar (libarchive) to unpack "
                         + archive)

    def check(name):
        p = os.path.realpath(os.path.join(dest, name))
        if p != root and not p.startswith(root + os.sep):
            raise ValueError("unsafe path in archive: " + name)

    if low.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                check(n)
            z.extractall(dest)
            # zip keeps unix modes in external_attr; restore exec bits
            for info in z.infolist():
                mode = info.external_attr >> 16
                if mode & 0o111:
                    os.chmod(os.path.join(dest, info.filename), mode & 0o777)
        return
    if low.endswith(".deb"):
        data = deb_data(archive)
        tf = tarfile.open(fileobj=io.BytesIO(data[1]), mode="r:" + data[0])
    else:
        tf = tarfile.open(archive)
    with tf:
        if hasattr(tarfile, "data_filter"):
            tf.extractall(dest, filter="data")
        else:
            for m in tf.getmembers():
                check(m.name)
            tf.extractall(dest)


def deb_data(path):
    """Return (tar mode, bytes) of data.tar.* inside a .deb (ar archive)."""
    with open(path, "rb") as fh:
        if fh.read(8) != b"!<arch>\n":
            raise ValueError("not a .deb file: " + path)
        while True:
            hdr = fh.read(60)
            if len(hdr) < 60:
                break
            name = hdr[:16].decode().strip().rstrip("/")
            size = int(hdr[48:58].decode().strip())
            body = fh.read(size)
            if size % 2:
                fh.read(1)
            if name.startswith("data.tar"):
                ext = name.rsplit(".", 1)[-1]
                mode = {"gz": "gz", "xz": "xz", "bz2": "bz2",
                        "tar": ""}.get(ext)
                if mode is None:
                    raise ValueError("unsupported %s in %s (try: sudo apt "
                                     "install ./%s)" % (name, path,
                                                        os.path.basename(path)))
                return mode, body
    raise ValueError("no data.tar in " + path)


def find_bundles(top, loose_so=False):
    """Yield (path, kind) for plugin bundles; does not descend into them.

    With loose_so, every .so outside a bundle counts as VST2 (TAL zips).
    """
    for root, dirs, files in os.walk(top):
        keep = []
        for d in sorted(dirs):
            ext = os.path.splitext(d)[1].lower()
            if ext in DEST:
                yield os.path.join(root, d), ext
            else:
                keep.append(d)
        dirs[:] = keep
        parts = root.lower().split(os.sep)
        for f in sorted(files):
            ext = os.path.splitext(f)[1].lower()
            if ext == ".clap":
                yield os.path.join(root, f), ".clap"
            elif ext == ".so" and (loose_so or any(
                    p in ("vst", "vst2", "lxvst", "linux_vst")
                    for p in parts)):
                yield os.path.join(root, f), ".vst"


def copy_bundles(top, loose_so=False):
    n = 0
    for src, kind in find_bundles(top, loose_so):
        dest_dir = os.path.expanduser(DEST[kind])
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, os.path.basename(src))
        if os.path.isdir(dest) and not os.path.islink(dest):
            shutil.rmtree(dest)
        elif os.path.lexists(dest):
            os.remove(dest)
        if os.path.isdir(src):
            shutil.copytree(src, dest, symlinks=True)
        else:
            shutil.copy2(src, dest)
        print("  installed %s" % dest)
        n += 1
    if not n:
        print("  no .vst3 / .clap / .lv2 / vst .so found in the archive")
    return n > 0


def find_apps(top):
    """Yield standalone programs in an unpacked archive: executable ELF
    files outside the plugin bundles (e.g. 'DURST' next to DURST.vst3)."""
    for root, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs
                   if os.path.splitext(d)[1].lower() not in DEST]
        for f in sorted(files):
            path = os.path.join(root, f)
            if (f.lower().endswith((".so", ".clap")) or os.path.islink(path)
                    or not os.access(path, os.X_OK)):
                continue
            with open(path, "rb") as fh:
                if fh.read(4) == b"\x7fELF":
                    yield path


def copy_apps(top, bin_dir):
    """Copy standalone programs to bin_dir ('PROBLEM 6' -> PROBLEM-6)."""
    bin_dir = os.path.expanduser(bin_dir)
    n = 0
    for src in find_apps(top):
        os.makedirs(bin_dir, exist_ok=True)
        dest = os.path.join(bin_dir, os.path.basename(src).replace(" ", "-"))
        if os.path.lexists(dest):
            os.remove(dest)
        shutil.copy2(src, dest)
        print("  installed %s" % dest)
        n += 1
    if not n:
        print("  no standalone program in the archive")
    elif bin_dir not in os.environ.get("PATH", "").split(os.pathsep):
        print("  note: %s is not in PATH" % bin_dir)
    return n > 0


def ask_local(pattern, yes=False):
    """Ask for the path of an archive the user downloaded by hand.

    The newest file matching pattern in ~/Downloads is offered (taken
    as is with --yes). Returns the path, or None to skip.
    """
    found = glob.glob(os.path.join(os.path.expanduser("~/Downloads"),
                                   pattern))
    default = max(found, key=os.path.getmtime) if found else ""
    if yes and default:
        print("  using %s" % default)
        return default
    try:
        ans = input("  path to the downloaded file%s (Enter to skip): "
                    % (" [%s]" % default if default else "")).strip()
    except EOFError:
        return None
    path = os.path.expanduser(ans.strip("'\"")) if ans else default
    if path and not os.path.isfile(path):
        print("  %s: no such file" % path)
        return None
    return path or None


def run(cmd, cwd=None):
    print("  $ " + " ".join(cmd))
    return subprocess.run(cmd, cwd=cwd).returncode == 0


def install(plan, yes, bin_dir=None):
    how = plan["how"]
    if how == "page":
        print("  download it from %s" % plan["url"])
        if plan.get("hint"):
            print("  " + plan["hint"])
        f = plan.get("local") and ask_local(plan["local"], yes)
        if not f:
            return False
        work = cache_path(os.path.basename(f) + ".d")
        safe_extract(f, work)
        if plan.get("apps_only"):
            return copy_apps(work, bin_dir) if bin_dir else False
        ok = copy_bundles(work)
        if bin_dir:
            copy_apps(work, bin_dir)
        return ok
    if how in ("dnf", "apt"):
        cmd = ["sudo", how, "install", plan["package"]]
        if not ask("  run: %s ?" % " ".join(cmd), yes):
            return False
        return run(cmd)
    if how in ("rpm", "deb"):
        f = download(plan["url"])
        pm = "dnf" if how == "rpm" else "apt"
        cmd = ["sudo", pm, "install", os.path.abspath(f)]
        if not ask("  run: %s ?" % " ".join(cmd), yes):
            return False
        return run(cmd)
    f = None
    for url in plan.get("urls") or [plan["url"]]:
        try:
            f = download(url)
            break
        except urllib.error.HTTPError as exc:
            print("  %s: %s" % (url, exc))
    if not f:
        return False
    work = cache_path(os.path.basename(f) + ".d")
    safe_extract(f, work)
    if how == "copy" and plan.get("apps_only"):
        return copy_apps(work, bin_dir) if bin_dir else False
    if how == "copy":
        ok = copy_bundles(work, plan.get("loose_so", False))
        if bin_dir:
            copy_apps(work, bin_dir)
        return ok
    if how == "u-he":
        scripts = []
        for root, dirs, files in os.walk(work):
            if "install.sh" in files:
                scripts.append(os.path.join(root, "install.sh"))
        if not scripts:
            print("  no install.sh in %s; copying bundles instead" % work)
            return copy_bundles(work)
        script = min(scripts, key=len)
        print("  running the u-he installer (it may ask questions)")
        return run(["bash", script], cwd=os.path.dirname(script))
    return False


# ----------------------------------------------------------------- find --

_PAREN = re.compile(r"\(([^()]*)\)")


def vendor_of(display):
    """'VST3i: TyrellN6 (u-he)' -> 'u-he' (skips '(2->6ch)' and the like)."""
    for g in reversed(_PAREN.findall(display)):
        if not re.match(r"^\d+(->\d+)?ch$|^mono$|^stereo$", g.strip(), re.I):
            return g.strip()
    return ""


def name_installed(name, host):
    """A plugin name given on the command line is installed: the name
    itself, or, for a catalog title such as "Dragonfly Reverb" (plugins
    DragonflyHallReverb, ...), any plugin the catalog entry matches."""
    if norm_name(name) in host.any_names:
        return True
    for e in CATALOG:
        if not e.get("hidden") and norm(e["title"]) == norm(name):
            return any(re.search(e["match"], r.get("name", ""), re.I)
                       for r in host.data["plugins"])
    return False


def wanted(items, host, apps=False):
    """Missing plugins of the items. With apps, plugin names given on the
    command line are kept even when installed (marked "installed"), to
    get their standalone program."""
    out, seen, installed = [], set(), 0
    for item in items:
        if os.path.exists(item):
            for proj in find_projects([item]):
                try:
                    ws = parse_project(proj)
                except Exception as exc:
                    print("cannot read %s: %s" % (proj, exc), file=sys.stderr)
                    continue
                for w in ws:
                    if w.get("unchecked") or w["format"] == "jsfx":
                        continue
                    k = (w["format"], w["key"])
                    if k in seen:
                        continue
                    seen.add(k)
                    if host.match(w) == "yes":
                        installed += 1
                        continue
                    w["vendor"] = vendor_of(w.get("display", ""))
                    w["have"] = sorted(host.any_names.get(
                        norm_name(w["name"]), ()))
                    out.append(w)
        else:
            w = {"format": "?", "key": item, "name": item,
                 "display": item, "vendor": ""}
            if name_installed(item, host):
                if not apps:
                    installed += 1
                    continue
                w["installed"] = True
            out.append(w)
    return out, installed


def cmd_find(args):
    host = live_host("live")
    if args.standalone:
        args.install = True
    missing, installed = wanted(args.items, host, bool(args.standalone))
    if not missing:
        print("No missing plugins (%d installed)." % installed)
        return 0

    rows, plans = [], []
    for w in missing:
        plan = resolve(w, args.refresh)
        rows.append((w, plan))
        if w.get("installed"):
            # Plugin is here already: only its standalone program, which
            # only archives have.
            if not plan or not (plan["how"] == "copy" or plan.get("local")):
                continue
            plan["apps_only"] = True
        if plan and plan["how"] != "-" and not any(
                (p.get("url"), p.get("package"))
                == (plan.get("url"), plan.get("package")) for p in plans):
            plans.append(plan)

    def fmt_of(w, p):
        # A bare name has no format; show what the vendor ships instead.
        if w["format"] == "?" and p and p.get("formats"):
            return p["formats"]
        return w["format"]

    wd = max(len(w["display"]) for w, _ in rows)
    wf = max([6] + [len(fmt_of(w, p)) for w, p in rows])
    print("%-*s  %-*s  %s" % (wf, "format", wd, "plugin", "source"))
    print("-" * (wf + wd + 46))
    for w, p in rows:
        if not p:
            src = "-  not in catalog"
        elif p["how"] == "-":
            src = "%s: no install method here (%s)" % (p["title"],
                                                         p.get("note", ""))
        elif p["how"] in ("dnf", "apt"):
            src = "sudo %s install %s" % (p["how"], p["package"])
            if p.get("path"):
                src += "  (has %s)" % p["path"]
        elif p["how"] == "page":
            src = "manual: %s" % p["url"]
            if p.get("local"):
                src += ", then --install asks for the zip"
        else:
            src = "%s %s [%s] %s" % (p["title"], p["version"], p["how"],
                                     p["url"])
            src = re.sub(r"  +", " ", src)
        if p and p.get("status"):
            src += "  (%s)" % p["status"]
        if w.get("installed"):
            src = "installed; " + (
                "standalone app from " + src if p and p["how"] == "copy"
                else "no standalone app here")
        print("%-*s  %-*s  %s" % (wf, fmt_of(w, p), wd, w["display"], src))
        if w.get("have"):
            print("%-*s  %-*s  (installed here only as %s)"
                  % (wf, "", wd, "", ", ".join(w["have"])))
    if installed:
        print("(%d plugin(s) from the projects are already installed)"
              % installed)

    if not args.install:
        if any(p["how"] != "page" or p.get("local") for p in plans):
            print("Use --install to install them.")
        return 1

    for p in plans:
        print()
        print("== %s %s" % (p["title"], p["version"]))
        try:
            install(p, args.yes, args.standalone)
        except Exception as exc:
            print("  failed: %s" % exc)

    print()
    print("Scanning again...")
    host = live_host("live")
    still = [w for w in missing
             if not (host.match(w) == "yes" if w["format"] != "?"
                     else name_installed(w["name"], host))]
    for w in missing:
        print("  %-3s %s" % ("-" if w in still else "ok", w["display"]))
    if still:
        print("%d plugin(s) still missing." % len(still))
    return 1 if still else 0


# --------------------------------------------------------------- remove --

def _rm_key(name):
    """'ZebraCM.64' (u-he VST2) -> 'zebracm'."""
    return norm_name(re.sub(r"\.64$", "", name))


def remove_targets(names, plugins):
    """Paths of the plugins called NAME: (home, system), sorted."""
    want = {_rm_key(n) for n in names}
    home = os.path.realpath(os.path.expanduser("~")) + os.sep
    found, mine, other = set(), set(), set()
    for rec in plugins:
        ns = [rec.get("name", "")] + list((rec.get("vst_ids") or {}).values())
        hit = want & {_rm_key(n) for n in ns if n}
        if not hit:
            continue
        found |= hit
        for path in [rec["path"]] + list(rec.get("links") or []):
            # The entry itself, not where a symlink points.
            where = os.path.join(os.path.realpath(os.path.dirname(path)),
                                 os.path.basename(path))
            (mine if where.startswith(home) else other).add(path)
    return sorted(mine), sorted(other), want - found


def remove_path(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.remove(path)


def cmd_remove(args):
    host = live_host("live")
    mine, other, unknown = remove_targets(args.names, host.data["plugins"])
    for n in args.names:
        if _rm_key(n) in unknown:
            print("%s: not installed here" % n)
    if not mine and not other:
        return 1
    for p in mine:
        print("  %s%s" % (p, " -> " + os.readlink(p)
                          if os.path.islink(p) else ""))
    for p in other:
        print("  %s  (system, not removed: use your package manager)" % p)
    if not mine:
        return 1
    if not ask("Remove %d file(s) / bundle(s) from your home?" % len(mine),
               args.yes):
        return 1
    for p in mine:
        try:
            remove_path(p)
            print("  removed %s" % p)
        except OSError as exc:
            print("  failed: %s: %s" % (p, exc))
    # Leftovers that are not plugins: u-he keeps the real files, presets
    # and license in ~/.u-he/<Product>.
    data = os.path.expanduser("~/.u-he")
    if os.path.isdir(data):
        for d in sorted(os.listdir(data)):
            if _rm_key(d) in {_rm_key(n) for n in args.names}:
                print("kept %s (u-he data, presets, license); remove it by "
                      "hand if you want" % os.path.join(data, d))
    return 0


def entry_source(e):
    ms = e["methods"]
    if any(m["type"] == "zip" for m in ms):  # the page is only a fallback
        ms = [m for m in ms if m["type"] != "page"]
    return ", ".join((m["repo"] + (" " + m["tags"]
                                   if m.get("tags") else ""))
                     if m.get("repo") else m.get("url") or
                     "dnf:%s apt:%s" % (m.get("dnf"), m.get("apt"))
                     for m in ms)


def installed_names():
    """Plugin names on this machine (live scan), 'lib' prefix dropped."""
    names = set()
    for rec in live_host("live").data["plugins"]:
        for n in [rec.get("name", "")] + list(
                (rec.get("vst_ids") or {}).values()):
            if n:
                names.add(n[3:] if n.startswith("lib") else n)
    return names


def latest_versions(entries, refresh=False):
    """{title: latest GitHub release tag ('v' dropped)} for entries with a
    GitHub method; '?' when it cannot be read. Cached like find."""
    repos = {}
    for e in entries:
        for m in e["methods"]:
            if m["type"] == "github":
                repos[e["title"]] = (m["repo"], m.get("tag"))
                break
        else:
            if e.get("upstream"):
                repos[e["title"]] = (e["upstream"], None)

    def one(key):
        repo, want = key
        try:
            tag = gh_release(repo, refresh, want).get("tag_name") or "?"
        except Exception:
            if want:  # a tag series: the repo's newest tag is another's
                return "?"
            # No releases, only tags (e.g. zam-plugins).
            try:
                url = ("https://api.github.com/repos/%s/tags?per_page=1"
                       % repo)
                tags = json.loads(fetch_cached(
                    url, "gh-" + repo.replace("/", "-") + "-tags.json",
                    refresh))
                tag = tags[0]["name"] if tags else "?"
            except Exception:
                return "?"
        # "v1.2" and "mo-mono-mmd-v0.1.0" -> version only
        return re.sub(r"^(.*-)?v(?=\d)", "", tag)

    uniq = sorted(set(repos.values()))  # The Usual Suspects share one
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        tags = dict(zip(uniq, pool.map(one, uniq)))
    return {t: tags[r] for t, r in repos.items()}


def cmd_list(args):
    want = norm(args.vendor or "")
    have = installed_names()
    have_n = {norm(n) for n in have}

    def mark(title, rx=None):
        if rx:
            hit = any(re.search(rx, n, re.I) for n in have)
        else:
            hit = norm(title) in have_n
        return title + "(i)" if hit else title

    entries = [e for e in CATALOG if not e.get("hidden") and (
        not want or norm(e["maker"]).startswith(want)
        or norm(e["title"]).startswith(want))]
    vers = latest_versions(entries, args.refresh)
    rows = []
    for e in entries:
        rows.append((mark(e["title"], e["match"]), e["maker"],
                     e.get("formats", ""), vers.get(e["title"], "-"),
                     e["status"], entry_source(e)))
    if not want or want in ("uhe", "u", "uh"):
        if want:
            for prod, (ver, url) in sorted(uhe_products(args.refresh)
                                           .items()):
                rows.append((mark(prod), "u-he", "vst2,vst3,clap", ver,
                             "free" if prod in UHE_FREE else "paid", url))
        else:
            rows.insert(0, ("(any)", "u-he", "vst2,vst3,clap", "-",
                            "free / paid", "every product with a Linux "
                            "build on %s (list u-he)" % UHE_INDEX))
    if args.free:
        rows = [r for r in rows if r[4].startswith("free")]
    if not rows:
        print("No plugins for %r in the catalog." % args.vendor)
        return 1
    makers = {r[1] for r in rows}
    head = ("plugin", "vendor", "formats", "version", "price", "source")
    if want:
        rows = [r[:1] + r[2:] for r in rows]
        head = head[:1] + head[2:]
    print(list_table(head, rows), end="")
    print("(i) = installed on this machine")
    if not args.free:
        # Without the (i) marks, so a diff only shows catalog / version
        # changes, not which machine it ran on.
        if not want:
            name = "catalog"
        elif len(makers) == 1:
            name = makers.pop()
        else:
            name = args.vendor
        name = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        path = os.path.join(common.RESULTS_DIR, name + ".txt")
        plain = [(re.sub(r"\(i\)$", "", r[0]),) + r[1:] for r in rows]
        os.makedirs(common.RESULTS_DIR, exist_ok=True)
        write_atomic(path, list_table(head, plain).encode())
        print("Saved %s" % os.path.relpath(path))
    return 0


def list_table(head, rows):
    w = [max(len(h), *(len(r[i]) for r in rows))
         for i, h in enumerate(head[:-1])]
    line = "  ".join("%%-%ds" % n for n in w) + "  %s"
    out = [line % head, "-" * (sum(w) + 2 * len(w) + 40)]
    out += [(line % tuple(c or "?" for c in r)).rstrip() for r in rows]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="plugin-helper",
        description="Find and install missing VST2/VST3/CLAP/LV2 plugins.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("find", help="find install sources for missing "
                                     "plugins")
    sp.add_argument("items", nargs="+", metavar="ITEM",
                    help="project file, directory, or plugin name")
    sp.add_argument("--install", action="store_true",
                    help="download and install what was found")
    sp.add_argument("-y", "--yes", action="store_true",
                    help="do not ask before sudo package installs")
    sp.add_argument("-s", "--standalone", nargs="?", const="~/bin",
                    metavar="DIR",
                    help="install, and also copy standalone programs from "
                         "the archive to DIR (default ~/bin); works for "
                         "installed plugins given by name too")
    sp.add_argument("--refresh", action="store_true",
                    help="reload u-he / GitHub release info (cache: 1 day)")
    sp.set_defaults(func=cmd_find)

    sp = sub.add_parser("list", help="show the built-in catalog, or the "
                                     "plugins of one vendor")
    sp.add_argument("vendor", nargs="?", metavar="VENDOR",
                    help="e.g. TAL or u-he (part of the name is enough)")
    sp.add_argument("-f", "--free", action="store_true",
                    help="only free plugins")
    sp.add_argument("--refresh", action="store_true",
                    help="reload the u-he products page (cache: 1 day)")
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("remove", help="remove an installed plugin (every "
                                       "format) from your home plugin dirs")
    sp.add_argument("names", nargs="+", metavar="NAME",
                    help="plugin name, e.g. ZebraCM or DURST")
    sp.add_argument("-y", "--yes", action="store_true",
                    help="do not ask before removing")
    sp.set_defaults(func=cmd_remove)

    args = ap.parse_args(argv)
    if platform.system() != "Linux":
        print("warning: written for Linux", file=sys.stderr)
    return args.func(args) or 0
