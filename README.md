# audio-plugin-scan

Inventory of installed Linux audio plugins, compare hosts, and check Reaper /
LMMS projects for missing plugins. Python 3 standard library only, nothing
to install.

## Layout

    bin/              the commands (run them from the checkout)
      plugin-scan       scan / compare / check / links    (section 1-3, 11)
      reapack-helper    missing JSFX via ReaPack          (section 4)
      plugin-helper     missing VST / CLAP / LV2          (section 5)
      plugin-summary    Markdown summary, compare 2 hosts (section 6)
      reaper-update     update REAPER                     (section 7)
      rpp-info          tracks and FX chains of a project (section 8)
      lmms-info         tracks and effects of an LMMS project (section 9)
      lmms2rpp          convert an LMMS project to REAPER (section 10)
      rpp-multi         one synth instance, several MIDI tracks (section 12)
    audioplug/        shared code (Python package)
      common.py         paths, downloads with a cache, prompts
      formats.py        formats, search folders, -f / -x filters
      lv2.py            LV2 bundle (Turtle) reader
      scanner.py        scan this machine
      hosts.py          host files and plugin matching
      reaper.py         REAPER install and reaper.ini plugin paths
      rpp.py            .RPP reader: block tree, plugins, tracks, FX chains
      carla.py          plugins inside Carla racks
      lmms.py           .mmp / .mmpz reader: plugins, tracks, mixer
      lmms2rpp.py       LMMS -> .RPP + ReaScript + steps
      multi.py          one multitimbral instance for several MIDI tracks
      virus.py          Virus Multi parts in an OsTIrus / Osirus state
      projects.py       find and read projects
      links.py          system plugins and their links in ~/.lv2 etc.
      cli/              one module per command in bin/
    tests/            python3 -m unittest discover -s tests
    scan-results/     host files (<hostname>.json) and summaries (.md)

To run the commands from anywhere, link them into a folder on your PATH
(the links keep working, the scripts find audioplug/ through them):

    ln -s "$PWD"/bin/* ~/.local/bin/

Moved from the old flat layout: `./plugscan.py` is now `bin/plugin-scan`,
`./plugin-helper.py` is `bin/plugin-helper`, and so on (same names
without `.py`). Arguments and output are unchanged. `bin/plugscan` was
later renamed to `bin/plugin-scan`; if you linked it into ~/.local/bin,
remove the old link: `rm ~/.local/bin/plugscan`.

## 1. Scan each host

    bin/plugin-scan scan                 # writes scan-results/<hostname>.json
    bin/plugin-scan scan -o laptop.json  # or any other path

scan-results/ is in the checkout, so you can scan,
then commit and push the new host file:

    bin/plugin-scan scan && git add scan-results && git commit -m "scan: $(hostname)"
    bin/plugin-scan scan --extra-path vst3:/mnt/data/plugins

Formats: VST2, VST3, LV2, CLAP, LADSPA, DSSI, Reaper JSFX.

Searched locations:
- env vars: VST_PATH, LXVST_PATH, VST3_PATH, LV2_PATH, CLAP_PATH, LADSPA_PATH, DSSI_PATH
- home: ~/.vst ~/.lxvst ~/.vst3 ~/.lv2 ~/.clap ~/.ladspa ~/.dssi
- system: /usr/lib, /usr/lib64, /usr/local/lib, /usr/local/lib64, /opt/lib*,
  /usr/lib/<arch>-linux-gnu (Debian/Ubuntu), each with vst, lxvst, vst3, lv2, clap, ladspa, dssi
- Reaper stock plugins: ~/opt/REAPER/Plugins, /opt/REAPER/Plugins
- Reaper JSFX: ~/.config/REAPER/Effects, <reaper>/InstallData/Effects
- LMMS bundled LADSPA: <libdir>/lmms/ladspa

Symlinked duplicates (e.g. lib -> lib64) are counted once.

## 2. Compare hosts

    bin/plugin-scan compare                          # every host in scan-results/
    bin/plugin-scan compare fedora-shift ubuntu      # host names or JSON paths
    bin/plugin-scan compare --all                    # every plugin, not only differences
    bin/plugin-scan compare -f lv2                   # only LV2
    bin/plugin-scan compare -f vst,clap              # vst = vst2 + vst3
    bin/plugin-scan compare -x jsfx,ladspa           # everything except these

-f/--only and -x/--exclude also work with check.

## 3. Check projects

    bin/plugin-scan check Song.RPP                       # against this machine, scanned now
    bin/plugin-scan check ~/Projects/Reaper --missing    # every .RPP/.mmp/.mmpz under a dir
    bin/plugin-scan check Song.RPP --host ubuntu --host slackbox   # saved hosts
    bin/plugin-scan check Song.RPP -a                # every host in scan-results/

Exit code is 1 when anything is missing, so it can be used in scripts.
"Backups" folders are skipped when a directory is given.

REAPER only loads plugins from its own path lists (Preferences > Plug-ins,
stored in `~/.config/REAPER/reaper.ini`). scan records those lists and marks
every VST2/VST3/CLAP/LV2 plugin REAPER can reach (symlinks count); check on
an .RPP shows "path" for a plugin that is installed but outside them, e.g. a
Fedora VST2 in `/usr/lib64/vst`, and says which folder to add. If `reaper.ini`
has no VST path yet, REAPER's default list is assumed (`~/.vst`, `~/.vst3`,
`/usr/lib/vst`, `/usr/lib/vst3`, `/usr/local/lib/vst`, `/usr/local/lib/vst3`),
and for CLAP `/usr/local/lib/clap`, `/usr/lib/clap`, `~/.clap `and
`%CLAP_PATH%` (REAPER 7 key: `clap_path_linux-x86_64`; VST key: `vstpath`).
Set `REAPER_INI` for a portable install. Host files scanned before this have
no REAPER info and are not checked for it.

Cells: yes = installed, name = only a plugin with the same name (different
file or URI), alt = same name but only in another format, - = missing,
path = installed but outside REAPER's plugin paths.

## 4. Missing Reaper JSFX: ReaPack helper

reapack-helper installs ReaPack and finds
which ReaPack repository provides each missing JSFX in a project.

    bin/reapack-helper install-reapack            # ReaPack .so into ~/.config/REAPER/UserPlugins
    bin/reapack-helper install-sws                # SWS extension (UserPlugins, Scripts); --force updates
    bin/reapack-helper find Song.RPP              # which repo/package has each missing JSFX
    bin/reapack-helper find Song.RPP --add        # add those repos to reapack.ini (REAPER closed)
    bin/reapack-helper find Song.RPP --download   # or fetch the files into Effects right away
    bin/reapack-helper find "Saike Tools/Basics/Saike_Pitch_Shift.jsfx"
    bin/reapack-helper repos                      # repositories in reapack.ini

ReaPack installs an effect to Effects/<repository name>/<category>/<file>, and
the .RPP stores that path, so "Saike Tools/..." points to the "Saike Tools"
repository. The script reads the repository list from reapack.com, plus the
remotes already in reapack.ini and any --repo URL, and caches the indexes in
~/.cache/reapack-helper for a day (--refresh to reload). Use -r DIR for a
non-default REAPER resource folder (e.g. a portable install).

After --add: start REAPER, Extensions > ReaPack > Synchronize packages, then
Browse packages and install the listed packages, so ReaPack keeps them
updated. --download needs no ReaPack, but the files are not tracked by it.

install-sws downloads the latest SWS/S&M release from GitHub
(reaper-oss/sws): reaper_sws-<arch>.so into UserPlugins and
sws_python64.py into Scripts. plugin-scan check shows "Extension SWS: ..."
when a project holds SWS data (e.g. SWSAUTOCOLOR) and whether each host
has it (host files from an older scan show "?"); rpp-info prints
"Extension data: SWS".

## 5. Missing VST / VST3 / CLAP / LV2: plugin helper

plugin-helper checks projects against this
machine and finds an install source for each missing plugin, the latest
version where possible.

    bin/plugin-helper find Song.RPP               # what is missing and where to get it
    bin/plugin-helper find Song.RPP --install     # download and install it
    bin/plugin-helper find ~/Projects/Reaper --install
    bin/plugin-helper find TyrellN6 Diva --install   # by plugin name
    bin/plugin-helper find DURST HERZRASEN -s     # + standalone apps to ~/bin
    bin/plugin-helper find "PROBLEM 6" -s ~/apps  # ... or to another dir
    bin/plugin-helper list                        # the built-in catalog
    bin/plugin-helper list TAL                    # one vendor's plugins
    bin/plugin-helper list TAL --free             # only the free ones
    bin/plugin-helper list u-he -f                # u-he, from u-he.com
    bin/plugin-helper list swtd                   # swtdr34mz synths and drums
    bin/plugin-helper list lemus                  # Lemus synths, drums, effects
    bin/plugin-helper find mo-mono-mmd -s         # Lemus Minimoog + its app
    bin/plugin-helper remove ZebraCM              # delete it from ~/.vst3, ~/.clap, ...

Sources, in the order they are tried for a plugin:
- u-he (any product, e.g. TyrellN6, Diva, Hive): the Linux build linked on
  u-he.com/products, unpacked; then u-he's own install.sh runs (it installs
  to ~/.u-he, ~/.vst3/u-he, ... and may ask questions). No sudo.
- Distro package with the exact file (VST2 .so or VST3 bundle the project
  names): looked up with `dnf provides` or `apt-file search`, so e.g. a
  VST2 Carla-Rack on Fedora gives "sudo dnf install Carla-vst". Plugins
  installed only in another format are marked "(installed here only as lv2)".
- GitHub releases (Surge XT, Dexed, Cardinal, OB-Xd, Dragonfly, ...): the
  latest release. An .rpm (with dnf) or .deb (with apt) is installed with
  sudo after asking; a .tar/.zip/.deb archive is unpacked and its .vst3,
  .clap, .lv2 and VST2 .so files are copied to ~/.vst3, ~/.clap, ~/.lv2,
  ~/.vst.
- The Usual Suspects (gearmulator, theusualsuspects.io): one catalog line
  per plugin (Osirus, OsTIrus, Vavra, Xenia, Nodal Red 2x, JE-8086, 88emu,
  Jade, CandyVerb, DigiSpace, OL-3S, Triplex-R/D/X-330; the synths also
  as FX versions such as OsirusFX), with the emulated device in the
  formats column (`plugin-helper list 'The Usual Suspects'`). The zip of
  the latest GitHub release for the missing plugin and format (a bare name
  gets VST3) is copied to the home plugin dirs like other archives. 88emu
  has only a player on Linux (headless CLAP plugin).
- swtdr34mz (github.com/swtdr34mz-afk, 38 synths and drum machines such as
  DURST, PROBLEM 6, UNFASSBAR-M, HERZRASEN, DRUMFRUIT, T000R!): the
  NAME-VERSION-Linux.tar.gz of the latest release of the plugin's own repo,
  copied like other archives (.vst3, .lv2, mostly .clap; the standalone
  app is not in every tarball). Plugins whose release
  has no Linux build yet get the swtdr34mz site printed instead.
- Lemus (lemusdev.org, 25 emulations of synths, drum machines and effects
  such as mo-mono-mmd, ro-drums-909, al-fx-quadgt): all in one GitHub repo
  (lemus-dev/lemus) with one tag series per plugin (mo-mono-mmd-v0.1.0);
  the newest release of the plugin's series is used, its
  NAME-VERSION-linux.tar.gz copied like other archives (.vst3, .lv2; -s
  also copies the standalone app). The device is in the formats column.
  ROMs are not included (put them in ~/.config/Lemus/ROMs).
- TAL (tal-software.com): the Linux zip of each plugin (VST2 .so, .vst3
  and .clap), copied to ~/.vst, ~/.vst3 and ~/.clap. Paid
  ones still need your license. Deprecated TAL plugins (Elek7ro, BassLine,
  Dub's, Effects, U-NO-62) have no Linux build; their page is printed.
- Distro packages (LSP, x42, Calf, ZynAddSubFX, ...): dnf or apt, with sudo,
  only if the package exists in your repositories, and after asking.
- Plugins that need a login or a form (Vital, Speedrum Lite,
  MT-PowerDrumKit, ...): the download page is printed.
- Vital: log in at https://account.vital.audio/ (free account) and
  download "Linux (zip)". `find Vital --install` then asks for that zip
  (offering the newest ~/Downloads/Vital*.zip) and copies Vital.so,
  Vital.vst3 and Vital.clap to ~/.vst, ~/.vst3 and ~/.clap; add -s to
  copy the Vital app to ~/bin too.
- Vitalium (the open-source Vital fork from DISTRHO-Ports): the distro
  package "vitalium" with dnf or apt if your repositories have it (Fedora:
  enable the Audinux copr first, `sudo dnf copr enable ycollet/audinux`).
  DISTRHO-Ports has no Linux binaries on GitHub, so elsewhere build it
  from source. "find Vital" points to it too.

For a plugin given by name, the format column shows the formats the vendor
ships on Linux where the catalog knows them, and the source ends with
(free), (paid) or (free, deprecated).

`list VENDOR` shows one vendor's plugins (the start of the vendor or
plugin name is enough: TAL, surge, lsp) with formats, the latest version
(GitHub release tag or u-he build; "-" for other sources), price (free, paid,
free tier, free, deprecated) and source; --free / -f keeps the free ones.
A name with (i) is installed on this machine (a live scan).
Without --free the table is also saved to scan-results/VENDOR.txt
(swtdr34mz.txt, tal.txt, u-he.txt; catalog.txt for plain `list`), without
the (i) marks, so `git diff scan-results` shows new versions and plugins.
`list u-he` reads u-he.com/products; Podolski, TyrellN6, Zebralette,
Protoverb and Triple Cheese are marked free.

LSP plugins are found by name ("LSP ...") or by the vendor in the project
("(LSP VST)"). Without dnf / apt, the LSP GitHub release (one .7z with
every format) is used; unpacking it needs `7z` (p7zip) or `bsdtar`
(libarchive).

--standalone / -s installs (no --install needed) and also copies the
standalone programs found in an archive (executables next to the plugin
bundles, e.g. the swtdr34mz apps) to ~/bin, or to the DIR given after -s;
spaces in the name become dashes ("PROBLEM 6" -> ~/bin/PROBLEM-6). For a
plugin given by name that is installed already, only its program is
copied (`find SOLARIUM-23A -s`). Put -s after the plugin
names, or give the DIR, so it does not take a name as DIR.

`remove NAME [...]` deletes the plugin in every format from the plugin
dirs in your home (~/.vst, ~/.vst3, ~/.clap, ~/.lv2, ...), after listing
the paths and asking (-y skips the question). A symlink is removed, not
what it points to. Copies in system dirs are only listed, since they belong
to a package. u-he's ~/.u-he/<Product> (presets, license) and standalone
programs in ~/bin are kept.

After --install the machine is scanned again and each plugin is shown as ok
or -. -y skips the sudo questions. Downloads and release info are cached in
~/.cache/plugin-helper (release info for a day, --refresh to reload). Set
GITHUB_TOKEN if you hit the GitHub API rate limit. To add a plugin, add an
entry to CATALOG in audioplug/cli/plugin_helper.py. JSFX are left to
reapack-helper.

## 6. Readable summary per host

plugin-summary turns the host files into one Markdown file per host,
with each plugin listed once with the formats it is installed in:

    bin/plugin-summary                            # scan-results/<host>.md for every host file
    bin/plugin-summary scan-results/ubuntu.json   # just one host
    bin/plugin-summary scan-results/ubuntu.json -o -   # print instead
    bin/plugin-summary -o ~/plugin-notes          # write somewhere else

Sections: System plugins, Home plugins (~/.vst, ~/.lv2, ...), Carla,
REAPER (its plugin paths, plugins installed outside them, bundled FX such
as ReaComp / ReaEQ, other bundled components, JSFX by folder) and LMMS
(bundled LADSPA), as far as they are in the scan. Each heading shows how
many plugins it lists ("System plugins (236)"), counting a plugin once
whatever formats it has, so the numbers can be tracked between scans.
Example lines:

    - Surge XT: clap, lv2, vst3
    - calf: ladspa, lv2 (52 plugins)
    - reacomp: vst2

An LV2 bundle is one line, with the number of plugins inside. Names are
matched ignoring case and punctuation, a "lib" prefix and a "_vst"
suffix, so libTAL-NoiseMaker.so and TAL-NoiseMaker.vst3 share a line;
SWH LADSPA files (alias_1407.so) share a line with their LV2 port
(alias-swh.lv2), and ZamComp-ladspa.so shares one with ZamComp.

To see what one host has and another lacks, compare two host files (or
host names from scan-results/), both ways:

    bin/plugin-summary -c ubuntu fedora-shift          # print
    bin/plugin-summary -c ubuntu fedora-shift -o .     # write ./ubuntu-vs-fedora-shift.md
    bin/plugin-summary -c ubuntu                       # ubuntu vs this machine, scanned now
    bin/plugin-summary -c ubuntu -p dexed              # only plugins with "dexed" in the name

For each direction there are up to three sections:

    ## On ubuntu, missing on fedora-shift (24)
    - Vital: clap, vst2, vst3

    ## On ubuntu, other formats or plugins on fedora-shift (18)
    - ZamComp: clap, ladspa, vst2, vst3 (fedora-shift has lv2)
    - calf: lv2 (3 plugins) [Calf Fluidsynth, Calf Pitch Tools, Calf Wavetable] (ubuntu has ladspa, lv2)

    ## On ubuntu, missing on fedora-shift: JSFX (44)
    - Saike Tools (16): Basics/Transience.jsfx, ...

The first section is plugins the other host does not have under any
format; the second is plugins it has, but not in these formats (or, for
an LV2 bundle, without the plugins listed in [ ]). Plugins are matched
the same way as in "plugin-scan compare" (file, LV2 URI or JSFX path, then
name), and a plugin also counts as there when it is inside a VST shell
library on the other host (REAPER's cache at scan time, e.g. LSP's
single lsp-plugins.vst3). "plugin-scan compare" gives the same answer as a
table by format, for any number of hosts.

## 7. Update REAPER

reaper-update checks reaper.fm for a newer REAPER and installs it over
the one you have, in the same folder:

    bin/reaper-update --check      # installed vs latest; exit 1 if an update exists
    bin/reaper-update -n           # dry run: what would be downloaded and run
    bin/reaper-update              # download and install (asks first)
    bin/reaper-update -y           # same, without asking
    bin/reaper-update -d ~/opt/REAPER   # if the folder is not found

The install folder is the one the `reaper` command points to, else
~/opt/REAPER or /opt/REAPER; the installed version is read from its
whatsnew.txt. The latest version and tarball (x86_64, aarch64, armv7l or
i686, from `uname -m` or --arch) come from reaper.fm/download.php. The
tarball is unpacked in a temp folder and its own install-reaper.sh runs with
`--install <parent of the folder>`, through sudo only when the folder is not
writable by you (e.g. /opt/REAPER). REAPER must be closed. Settings in
~/.config/REAPER, desktop entries and the /usr/local/bin symlink are left as
they are. --force reinstalls the same version. After installing, the new
entries of whatsnew.txt (everything newer than the old version) are printed.

## 8. REAPER project: tracks and FX chains

rpp-info lists every track of an .RPP with its FX in chain order and the
state of each FX (plugin-scan check stays the place for the per-plugin
summary across hosts):

    bin/rpp-info Song.RPP
    bin/rpp-info Song.RPP -r                   # also volume, pan, sends, receives
    bin/rpp-info Song.RPP -c                   # also mark plugins missing here
    bin/rpp-info Song.RPP --host ubuntu        # ... or on saved hosts (-a: all)
    bin/rpp-info ~/Music/REAPER/Production     # every .RPP under a dir

Example:

    == Song.RPP
    Master: masterLimiter (v)
    1 Drums
    2   Kick: ReaEQ (v) -> "Kick comp" ReaComp (-)
    3   Snare top [muted, FX off]: gfxanalyzer (x)
          take "snare.wav": SaikeMultiSpectralAnalyzer (v)
    4 Synth: Surge XT (v) -> Bus FX [Dragonfly Hall Reverb (v, missing) -> SpectrumAnalyzer (-)] (v)
        input FX: ReaTune (v)
    5 Pads: Carla-Rack [Yoshimi (path)] (v) -> Calf Reverb (v)

- (v) active, (-) bypassed, (x) offline.
- Tracks inside a folder are indented. [muted] and [FX off] (the track's
  FX button) follow the name.
- A renamed FX shows its name in quotes, then the plugin.
- A container lists its FX in [ ], a Carla rack the plugins inside it.
- Input FX (record FX), take FX and the master chain have their own lines.
- With -c / --host / -a: "missing", "name", "alt" or "path" after the
  state, as in plugin-scan check (with several hosts: "ubuntu: missing").
  Exit code 1 when anything is missing.

With -r every track also gets its mix and routing: volume, pan, channel
count, where it goes (master, its folder, or "no master send"), and its
receives (<-) and sends (->) with audio channels, MIDI channels, send
volume / pan / mode when not the default. Useful when one sound passes
several tracks, e.g. after rpp-multi -u:

    bin/rpp-info -r ~/Music/REAPER/OsTIrus-multi.RPP
    1 OsTIrus (multi): OsTIrus (v)
        0.0 dB, C, 6 ch, no master send
        <- 2 Noomed2Chord: MIDI all -> ch 1
        <- 3 Astr@: MIDI all -> ch 2
        -> 4 OsTIrus out 1/2: audio 1/2
        -> 5 OsTIrus out 3/4: audio 3/4 -> 1/2
    2 Noomed2Chord
        MIDI only (volume and pan do not change the sound)
        -> 1 OsTIrus (multi): MIDI all -> ch 1
    4 OsTIrus out 1/2
        0.0 dB, C, -> master
        <- 1 OsTIrus (multi): audio 1/2

For OsTIrus / Osirus (Gearmulator Virus) the parts of the Multi that get
MIDI from the receives are listed too, read from the plugin state: part,
MIDI channel, patch name, output set in the synth, and the track that
output reaches (plugin outputs 1/2, 3/4, 5/6 = Out 1, 2, 3):

    1 OsTIrus (multi): OsTIrus (v)
        0.0 dB, C, 6 ch, no master send
        part 1: ch 1 "Noomed2 MS", Out 1 L+R -> 4 OsTIrus out 1/2
        part 2: ch 2 "Astr@", Out 3 L+R -> 6 OsTIrus out 5/6

A track is "MIDI only" when it has no FX, no master send and no audio
sends; then its own volume and pan do nothing. The sends are post-fader
unless shown otherwise, so the volume and pan of the sending track count
too (here: part pan in the synth, track 1, then track 4).

## 9. LMMS project: tracks, instruments and effects

lmms-info does the same for LMMS .mmp / .mmpz projects (LMMS 1.2 and
1.3): every track in song editor order with its instrument and effect
chain, then the pattern (Beat/Bassline) editor's tracks and the mixer:

    bin/lmms-info Song.mmpz
    bin/lmms-info Song.mmpz -c                 # also mark plugins missing here
    bin/lmms-info Song.mmpz --host ubuntu      # ... or on saved hosts (-a: all)
    bin/lmms-info ~/lmms/projects              # every .mmp / .mmpz under a dir

Example:

    == Song.mmpz
    LMMS 1.2.2
    1 Lead [mixer 1]: tripleoscillator (v) -> LADSPA caps/Plate (v) -> bassbooster (-)
    2 Keys [muted, FX off]: VST Dexed (v) -> LV2 hall (v, missing)
    3 Pads [mixer 2, solo]: Carla Rack [Surge XT (v, path), Calf Reverb (-)] (v)
    4 Beat/Bassline 0 [pattern]
    5 Vocals [sample]: VST TAL-Reverb-4 (v)
    6 Automation track [automation]
    Pattern editor:
    1 Kicker: kicker (v)
    Mixer:
    0 Master: eq (v)
    1 Lead bus
    2 FX 2 [muted]

- (v) on, (-) off. The instrument comes first, then the effects.
- Tags after the name: track type (pattern, sample, automation), the
  mixer channel when it is not the master, muted, solo, and FX off (the
  track's effect chain switch).
- External plugins show their format: VST (VeSTige / VST effect, by file
  name), LADSPA library/plugin, LV2 (last part of the URI). Lowercase
  names (tripleoscillator, kicker, eq) are LMMS built-ins and are not
  checked.
- A Carla rack lists the plugins inside it with their own state.
- The pattern editor's tracks are shared by all pattern tracks, so they
  are listed once.
- Mixer: the master, channels with effects and channels a track uses.
- With -c / --host / -a: "missing", "name", "alt" or "path" after the
  state, as in plugin-scan check. Exit code 1 when anything is missing.

## 10. Convert an LMMS project to REAPER

    bin/lmms2rpp Song.mmpz                 # writes Song-reaper/ next to it
    bin/lmms2rpp Song.mmpz -o ~/REAPER/Song
    bin/lmms2rpp Song.mmpz -n              # only print tracks and steps

Writes into the output folder:

- Song.RPP: tempo and time signature, one track per LMMS track with one
  MIDI item per pattern (notes and velocities), the pattern
  (Beat/Bassline) editor's tracks in a "Pattern editor" folder with
  every pattern clip of the song as MIDI items, sample tracks as audio
  items, volume, pan, mute and solo. A mixer channel used by one track
  only is merged into that track: its effects come after the track's
  own and its volume and sends move to the track ("+ mixer 2" in the
  listing). Channels shared by several tracks become bus tracks with
  sends.
- Song-plugins.lua: a ReaScript that adds the plugins. REAPER keeps a
  binary state for each plugin, which cannot be written by hand, so the
  plugins are added through the REAPER API instead: open Song.RPP, then
  Actions > Show action list > New action > Load ReaScript..., choose
  the file, Run. For each plugin it tries the original first (same VST /
  LV2, the LV2 port of a LADSPA plugin, e.g. "Calf Reverb", "C* Plate"),
  then a close alternative (Surge XT for LMMS synths, ZynAddSubFX,
  Geonkick for kicker), then a stock REAPER stand-in (ReaSynth, ReaEQ,
  ReaComp, ReaDelay, ReaVerbate, ...). AudioFileProcessor becomes
  ReaSamplOmatic5000 with the same sample loaded. The ReaScript console
  lists what was added. Plugins start with default settings.
- <track>.xmz: the ZynAddSubFX sound of each Zyn track (load it in the
  ZynAddSubFX window).
- <track>.carxp: each Carla rack's saved state. The plugins inside the
  rack are added to the track directly; load the .carxp into Carla-Rack
  instead to get their settings back.
- Song-steps.txt: the same text the command prints: the tracks with
  "LMMS plugin => what is tried", then numbered steps for what is left:
  LMMS-only instruments (render with File > Export Tracks... and put the
  WAVs on the tracks), missing samples, automation (with what it
  controls, e.g. "Mixer 1 Kick: volume"), arpeggiator, skipped effects.

Not converted: automation, effect and synth settings, LMMS instrument
envelopes / filters, tempo changes.

## 11. System plugins linked from home folders

Some hosts only look in the home folders: LMMS's Carla (LV2 only in
`~/.lv2`, `/usr/lib/lv2`, `/usr/local/lib/lv2`), Flatpak DAWs, or a Carla
rack saved on Ubuntu and opened on Fedora (`/usr/lib64/lv2` not in its
paths). A link in the home folder makes a system plugin visible there.

    bin/plugin-scan links                  # every system plugin, linked or not
    bin/plugin-scan links --missing        # only the ones without a home link
    bin/plugin-scan links -f lv2 --link -n # show the links it would create
    bin/plugin-scan links -f lv2 --link    # create them, e.g. ~/.lv2/x42.lv2

For VST2, VST3, LV2, CLAP, LADSPA and DSSI, each top-level entry of the
system folders (`/usr/lib*/<fmt>`, `/usr/local/lib*/<fmt>`, `/opt/lib*`,
`/usr/lib/<arch>-linux-gnu/<fmt>`) gets one line:

    LV2  (home: ~/.lv2)
      linked  /usr/lib64/lv2/calf.lv2     ~/.lv2/calf.lv2
      -       /usr/lib64/lv2/x42.lv2
      copy    /usr/lib64/lv2/yoshimi.lv2  ~/.lv2/yoshimi.lv2 is a real copy (same files)
      other   /usr/lib64/lv2/zyn.lv2      ~/.lv2/zyn.lv2 -> /usr/lib/lv2/zyn.lv2
      broken  ~/.lv2/old.lv2              -> /usr/lib/lv2/old.lv2
      home    ~/.lv2/my.lv2               -> /home/me/src/my.lv2/build
      5 in system folders: 1 linked, 1 not linked, 1 copy in home, 1 other link, 1 broken link

linked = a home symlink points to it (or the home folder itself is a link
to the system folder), - = no link, copy = a real file or folder with the
same name in home (it may be an older version that hides the system one),
other = a home link with this name points somewhere else, broken = a home
link whose target is gone, home = a home link to a place outside the
system folders (hidden with --missing). VST2 links go to `~/.vst`.
--link only adds links for "-" lines; it never replaces or removes
anything.

A copy is also found when the home name differs only in case or
punctuation (`~/.lv2/X42.lv2`). For each copy it says "same files", or
"different files" with, for each side, the version (VST3 moduleinfo.json,
LV2 Turtle), the date of the newest file and whether the main binary has
debug info, is not stripped or is stripped:

    copy    /usr/lib64/vst3/Dexed.vst3  ~/.vst3/Dexed.vst3 is a real copy (different files;
            home 1.1.0, 2026-11-06, debug info; system 1.1.0, 2026-11-09, stripped)

Replace home copies with links to the system copy (the home copy is moved,
not deleted, to `~/.local/share/audio-plugin-scan/backup/<date-time>/`,
e.g. `.../.vst3/Dexed.vst3`):

    bin/plugin-scan links --relink -n      # show what it would do
    bin/plugin-scan links --relink         # asks for each copy
    bin/plugin-scan links --relink -y      # no questions

A copy whose home version is higher than the system one is kept unless
--force is given. To undo: remove the link and move the backup back.

At the end, plugins are grouped by name (file name without .vst3, .lv2,
.clap, .vst, .so; case and punctuation ignored), for names found in more
than one format or with a copy in both home and system. Real plugins
that are only in home are included here as "home". A copy is marked
same, same version, older, home newer or unknown (no version found):

    By name (more than one format, or a copy in home and system)
      Dexed       vst3 system + home copy (same version), clap home
      lsp-plugins vst2 system -, vst3 system -, lv2 system linked
      Surge XT    vst3 system -, clap system -

## 12. One synth instance for several MIDI tracks (Virus Multi mode)

Every OsTIrus (Gearmulator Virus TI) instance emulates the Virus DSPs all
the time, so two instances use about twice the CPU, even when silent. The
Virus has a Multi mode with up to 16 parts, each on its own MIDI channel,
so one instance can play all of them:

    bin/rpp-multi ~/Music/REAPER/OsTIrus.RPP          # -> OsTIrus-multi.RPP
    bin/rpp-multi Song.RPP -n 4                       # at least 4 parts
    bin/rpp-multi Song.RPP -e -o ~/.config/REAPER/ProjectTemplates/Virus-multi.RPP
    bin/rpp-multi Song.RPP -p "Some synth"            # another plugin

    == OsTIrus.RPP -> OsTIrus-multi.RPP
    CLAPi: OsTIrus (The Usual Suspects) copied from track "Noomed2Chord"
    1   OsTIrus (multi): OsTIrus
    2   Noomed2Chord: MIDI -> OsTIrus (multi) ch 1, 1 item
    3   AftrglowMS: MIDI -> OsTIrus (multi) ch 2

It writes a new project (the source is not changed): a new instrument
track with the first OsTIrus instance (its FX chain and saved state are
copied, so the format, CLAP / VST3 / VST, is the one used in the source
project), and the tracks that had OsTIrus become MIDI-only tracks: no FX,
no master send, MIDI input with monitoring, and a send to the instrument
track that carries MIDI only, all channels -> channel 1 for the first
track, 2 for the second, ... So the MIDI items stay as they are. Empty
"Part N" tracks are added up to -n parts (default 2). Sends from the old
tracks to buses now come from the instrument track. The other instances
and FX after them are removed (listed as "dropped FX").

-u N adds one audio track per stereo output of the synth, so each part
can have its own FX (EQ, analyzer, ...): OsTIrus (Virus TI) has 3
stereo outputs, so

    bin/rpp-multi OsTIrus.RPP -u 3

adds "OsTIrus out 1/2", "out 3/4" and "out 5/6", each receiving its pair
from the instrument track (audio only), which then has 6 channels and no
master send. In the synth's Multi set each part's output: Out 1 plays on
"out 1/2", Out 2 on "out 3/4", Out 3 on "out 5/6". If a part is silent,
check the routing button in the plugin's FX window: outputs 1-6 should go
to track channels 1-6.

-e writes a template: only the instrument track and -n empty MIDI tracks,
with the source's project settings (tempo, ...). Save it to
~/.config/REAPER/ProjectTemplates/ to get it in File > New project from
template.

Then, once, in the synth: switch the Virus play mode from Single to
Multi, load a patch into each part, check that part N listens on MIDI
channel N, and save the project. Only the first instance's sound is
copied; save the other patches from their instances in the old project
first. REAPER keeps plugin state as binary data, which is why the
instance is taken from an existing project instead of being written from
scratch: add OsTIrus (CLAP if you like) to a track once, save, and run
rpp-multi on that project.

## How plugins are matched

- LV2: by plugin URI (what Reaper stores in .RPP).
- VST2 / VST3 / LADSPA / DSSI: by file name (e.g. Dexed.vst3, reaeq.vst.so),
  case-insensitive, ".so" ignored. Falls back to the plugin name.
- VST2 / VST3 inside a shell library (one file with many plugins, e.g.
  LSP 1.2's lsp-plugins.so): scan reads REAPER's plugin cache
  (reaper-vstplugins64.ini) and records the plugin ids in each file, so a
  project that names an old per-plugin file (multisampler-x12.so) still
  matches by the id it stores, as in REAPER. Id and name must both match.
  Needs a new scan on each host.
- CLAP: by plugin name (Reaper stores the CLAP id, which a file scan cannot see).
- JSFX: by path relative to the Effects folder.
- LMMS: VeSTige / VST effect file, LADSPA library file, LV2 URI. Built-in
  LMMS instruments and effects are listed but not checked.
- Carla in Reaper and LMMS: the plugins inside a Carla-Rack / Carla-Patchbay (VST2
  or LV2) are read from the Carla state saved in the .RPP (base64) or the
  .mmpz (plain XML) and listed as "Carla-Rack > LV2: Yoshimi" or
  "Carla Rack > LV2: Surge XT". A plugin used many times is listed once. Carla's internal plugins and SF2/SFZ files
  are skipped. Carla also saves its own search paths (LV2_PATH, VST2_PATH,
  ...) in that state and uses them when the project loads; a plugin found
  only outside them is shown as "path" (e.g. Yoshimi in /usr/lib64/lv2 on
  Fedora when the project was made on Ubuntu).

## Not covered yet

Flatpak plugin extensions, Windows plugins under Wine/yabridge, plugin
versions.
