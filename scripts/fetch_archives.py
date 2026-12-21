#!/usr/bin/env python3
"""
fetch_archives.py - download all archive links from an HTML page and unpack what is possible.

Usage:
    ./fetch_archives.py URL [-d DIR]

- Everything is downloaded to DIR (default: ./downloading). Existing files are not re-downloaded.
- Each archive is unpacked into DIR/extracted/<archive name>/ if this system can handle it.
  Existing files are never overwritten, and already unpacked archives are skipped.
- Archives that cannot be unpacked here (missing tool) are kept and listed at the end.

Unpacking support:
  zip, tar, tar.gz/tgz, tar.bz2, tar.xz, gz, bz2, xz : built into Python, nothing to install
  rar : needs 'unrar' or '7z' (with RAR support)
  7z, cab, iso, zst, lz, z : need '7z' (or '7zz')
"""

import argparse
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
import zlib
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, urlsplit, urlunsplit, quote, unquote

EXTS = (
    ".zip", ".rar", ".7z", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2",
    ".tar.xz", ".txz", ".tar.zst", ".gz", ".bz2", ".xz", ".zst", ".lz",
    ".cab", ".iso", ".z",
)
TAR_EXTS = (".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")
SINGLE_EXTS = {".gz": "gzip", ".bz2": "bz2", ".xz": "lzma"}
UA = "Mozilla/5.0 (X11; Linux x86_64) fetch_archives/1.0"


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            for k, v in attrs:
                if k == "href" and v:
                    self.links.append(v)


def clean_url(url):
    """Percent-encode spaces and other unsafe characters; keep existing %XX as is."""
    p = urlsplit(url)
    path = quote(p.path, safe="/%:@&=+$,;~()'!*")
    query = quote(p.query, safe="=&%+/:;,@?~()'!*$")
    return urlunsplit((p.scheme, p.netloc, path, query, ""))


def http_open(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60)


def archive_name(path):
    name = os.path.basename(unquote(path))
    return name if name.lower().endswith(EXTS) else None


def split_ext(name):
    """Return (stem, ext) using the longest matching archive extension."""
    low = name.lower()
    for ext in sorted(EXTS, key=len, reverse=True):
        if low.endswith(ext):
            return name[: -len(ext)], ext
    return name, ""


def download(url, dest):
    if os.path.exists(dest):
        print("skip (exists): %s" % os.path.basename(dest))
        return True
    tmp = dest + ".part"
    print("download: %s" % url)
    try:
        with http_open(url) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        os.rename(tmp, dest)
        return True
    except Exception as e:
        print("FAILED: %s (%s)" % (url, e), file=sys.stderr)
        if os.path.exists(tmp):
            os.remove(tmp)
        return False


# ---- extractors: each returns True on success, raises or returns False on failure ----

def x_zip(path, outdir):
    with zipfile.ZipFile(path) as z:
        for m in z.infolist():
            if os.path.exists(os.path.join(outdir, m.filename)):
                continue
            z.extract(m, outdir)
    return True


def x_tar(path, outdir):
    with tarfile.open(path) as t:
        for m in t.getmembers():
            if os.path.lexists(os.path.join(outdir, m.name)):
                continue
            try:
                t.extract(m, outdir, filter="data")
            except TypeError:  # Python older than 3.12 has no 'filter'
                t.extract(m, outdir)
    return True


def x_single(path, outdir, module_name, stem):
    mod = __import__(module_name)
    target = os.path.join(outdir, stem)
    if os.path.exists(target):
        return True
    with mod.open(path, "rb") as src, open(target, "wb") as dst:
        shutil.copyfileobj(src, dst)
    return True


def find_7z():
    return shutil.which("7z") or shutil.which("7zz")


def x_7z(path, outdir):
    exe = find_7z()
    # -aos: skip existing files, -y: assume yes
    return subprocess.call([exe, "x", "-aos", "-y", "-o" + outdir, path],
                           stdout=subprocess.DEVNULL) == 0


def x_unrar(path, outdir):
    # -o-: do not overwrite existing files
    return subprocess.call(["unrar", "x", "-o-", "-y", path, outdir + os.sep],
                           stdout=subprocess.DEVNULL) == 0


def pick_extractor(ext, stem):
    """Return a function(path, outdir) usable on this system, or None."""
    if ext == ".zip":
        return x_zip
    if ext in TAR_EXTS:
        return x_tar
    if ext in SINGLE_EXTS:
        try:
            __import__(SINGLE_EXTS[ext])
            return lambda p, o: x_single(p, o, SINGLE_EXTS[ext], stem)
        except ImportError:
            return x_7z if find_7z() else None
    if ext == ".rar":
        if shutil.which("unrar"):
            return x_unrar
        if find_7z():
            return x_7z
        return None
    # 7z, cab, iso, zst, tar.zst, lz, z
    return x_7z if find_7z() else None


def unpack(path, outroot):
    """Return 'ok', 'skipped', 'unsupported' or 'failed'."""
    name = os.path.basename(path)
    stem, ext = split_ext(name)
    outdir = os.path.join(outroot, stem)
    done = os.path.join(outdir, ".unpacked")
    if os.path.exists(done):
        print("skip (already unpacked): %s" % name)
        return "skipped"
    func = pick_extractor(ext.lower(), stem)
    if func is None:
        print("cannot unpack here (no tool): %s" % name)
        return "unsupported"
    os.makedirs(outdir, exist_ok=True)
    print("unpack: %s -> %s" % (name, outdir))
    try:
        ok = func(path, outdir)
    except Exception as e:
        print("FAILED to unpack: %s (%s)" % (name, e), file=sys.stderr)
        return "failed"
    if ok:
        open(done, "w").close()
        return "ok"
    print("FAILED to unpack: %s" % name, file=sys.stderr)
    return "failed"


def file_crc32(path):
    crc = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            crc = zlib.crc32(chunk, crc)
    return crc & 0xFFFFFFFF


def build_index(outroot, index_path):
    """Write 'CRC32  size  path' for every unpacked file, path relative to outroot."""
    rows = []
    for root, dirs, names in os.walk(outroot):
        dirs.sort()
        for n in sorted(names):
            if n == ".unpacked":
                continue
            full = os.path.join(root, n)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            try:
                rows.append((os.path.relpath(full, outroot), os.path.getsize(full), file_crc32(full)))
            except OSError as e:
                print("index: cannot read %s (%s)" % (full, e), file=sys.stderr)
    rows.sort()
    with open(index_path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write("# CRC32    size        path (relative to %s)\n" % outroot)
        for path, size, crc in rows:
            f.write("%08x  %10d  %s\n" % (crc, size, path))
    return len(rows)


def main():
    ap = argparse.ArgumentParser(description="Download and unpack archives linked from a web page.")
    ap.add_argument("url")
    ap.add_argument("-d", "--dir", default="downloading")
    args = ap.parse_args()

    os.makedirs(args.dir, exist_ok=True)
    outroot = os.path.join(args.dir, "extracted")
    os.makedirs(outroot, exist_ok=True)

    with http_open(args.url) as r:
        charset = r.headers.get_content_charset() or "utf-8"
        html = r.read().decode(charset, errors="replace")
        base = r.geturl()

    p = LinkParser()
    p.feed(html)

    seen = set()
    files = []
    for href in p.links:
        full = clean_url(urljoin(base, href.split("#")[0].strip()))
        if urlparse(full).scheme not in ("http", "https"):
            continue
        name = archive_name(urlparse(full).path)
        if name and full not in seen:
            seen.add(full)
            files.append((full, name))

    print("found %d archive link(s)" % len(files))

    unsupported = []
    failed = []
    for url, name in files:
        dest = os.path.join(args.dir, name)
        if not download(url, dest):
            failed.append(name)
            continue
        result = unpack(dest, outroot)
        if result == "unsupported":
            unsupported.append(name)
        elif result == "failed":
            failed.append(name)

    index_path = os.path.join(args.dir, "index.txt")
    count = build_index(outroot, index_path)
    print("index: %d file(s) written to %s" % (count, index_path))

    print("")
    print("done: %d archive(s) found" % len(files))
    if unsupported:
        print("downloaded but not unpacked (install 7z / unrar and re-run):")
        for n in unsupported:
            print("  " + n)
    if failed:
        print("failed:")
        for n in failed:
            print("  " + n)


if __name__ == "__main__":
    main()
