#!/usr/bin/env python3
"""Zip a directory the right way: the archive contains a single top-level
folder, mtimes are preserved, and non-ASCII filenames get the UTF-8 (EFS)
flag so Windows tools don't render Cyrillic as mojibake.

    zip-tree.py <folder> [out.zip] [--no-git] [--only-tracked] [--exclude GLOB]...

    --no-git            leave out the .git directory
    --only-tracked      include only files git tracks (see below)
    --exclude GLOB      skip paths matching GLOB, repeatable

macOS's /usr/bin/zip stores UTF-8 name bytes WITHOUT setting the flag in the
general-purpose bits (Info-ZIP 3.0), so a CP437 reader shows "___Γòñ├╝Γò╡Γò¿Γò¥.txt"
instead of "___см.txt". `ditto -c -k --keepParent` has the same flaw. Python's
zipfile sets bit 11 for every non-ASCII name, which is what this uses.

Why you must not run `zip -r x.zip .` from inside the folder: the entries then
have no folder prefix and unzipping scatters the contents into the current
directory. Either run zip from the parent directory, or use this script, which
always stores paths prefixed with the folder's own name.

--only-tracked and what it is for
---------------------------------
A source tree is not its directory listing. This repo is 1.3 GiB on disk and
125 MiB of it is the project: `build*/` (632 MiB of object files), `.beads/`
(477 MiB of embedded Dolt) and `rust/target/` are outputs you rebuild with one
cmake command, and zipping them makes an archive that is mostly compiled
garbage. `git ls-files` already encodes what belongs to the project, so
--only-tracked asks git rather than keeping a second exclusion list that would
drift. It also means the archive matches a fresh clone plus untracked files you
deliberately chose not to commit.

Note on names: git stores NFC, macOS's filesystem hands back NFD, so paths are
compared normalised. Without that, every Cyrillic filename silently fails to
match and vanishes from the archive.
"""
import fnmatch
import os
import subprocess
import sys
import unicodedata
import zipfile


def nfc(s):
    """Compare filenames the way git stores them, not the way HFS+ hands them back."""
    return unicodedata.normalize("NFC", s)


def tracked_paths(src):
    out = subprocess.run(["git", "-C", src, "ls-files", "-z"], capture_output=True)
    if out.returncode != 0:
        raise SystemExit("--only-tracked needs a git repository: %s" % src)
    return {nfc(p.decode("utf-8", "surrogateescape")) for p in out.stdout.split(b"\0") if p}


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    src = os.path.abspath(argv[1]).rstrip(os.sep)
    base = os.path.basename(src)
    args = argv[2:]
    out, excludes = None, []
    for i, a in enumerate(args):
        if a == "--exclude":
            if i + 1 >= len(args):
                print("--exclude needs a pattern")
                return 2
            excludes.append(args[i + 1])
        elif a.startswith("--"):
            continue
        elif args[i - 1:i] != ["--exclude"]:
            out = a
    out = out or base + ".zip"
    skip_git = "--no-git" in args
    only_tracked = "--only-tracked" in args
    if not os.path.isdir(src):
        print("not a directory: %s" % src)
        return 1
    tracked = tracked_paths(src) if only_tracked else None

    def keep(rel):
        if only_tracked and nfc(rel) not in tracked:
            return False
        parts = rel.split(os.sep)
        for pat in excludes:
            if any(fnmatch.fnmatch(p, pat) for p in parts) or fnmatch.fnmatch(rel, pat):
                return False
        return True

    # First pass: what goes in. Directories are derived, so no empty ones survive.
    files = []
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames.sort()
        if skip_git and ".git" in dirnames:
            dirnames.remove(".git")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, src)
            if keep(rel):
                files.append((full, rel))

    dirs = set()
    for _, rel in files:
        parent = os.path.dirname(rel)
        while parent and parent != ".":
            dirs.add(parent)
            parent = os.path.dirname(parent)

    skipped = sum(len(f) for _, _, f in os.walk(src)) - len(files)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for d in sorted(dirs):
            z.write(os.path.join(src, d), os.path.join(base, d))
        for full, rel in files:
            z.write(full, os.path.join(base, rel))

    zf = zipfile.ZipFile(out)
    infos = zf.infolist()
    zf.close()
    nonascii = [i for i in infos if any(ord(c) > 127 for c in i.filename)]
    flagged = [i for i in nonascii if i.flag_bits & 0x800]
    tops = {i.filename.split("/")[0] for i in infos}
    escaping = [i.filename for i in infos if not i.filename.startswith(base + "/")]
    def top2(n):
        parts = n.split("/")
        return parts[1] if len(parts) > 1 else ""

    # Only the regenerable STATE is a problem. The nine tracked .beads files (config, git
    # hooks, README) are part of the repository and belong in the archive; the embedded Dolt
    # database and its backups do not.
    odd = [i.filename for i in infos
           if top2(i.filename).startswith("build")
           or "/.beads/embeddeddolt/" in i.filename
           or "/.beads/backup/" in i.filename
           or (top2(i.filename) == "rust" and "/target/" in i.filename)]

    print("%s\n  %d files + %d dirs -> %.1f MiB (skipped %d files)"
          % (out, len(files), len(dirs), os.path.getsize(out) / 1048576, skipped))
    print("  top-level entries: %s" % sorted(tops))
    print("  non-ASCII names: %d, of which UTF-8 flagged: %d" % (len(nonascii), len(flagged)))
    if escaping:
        print("  PROBLEM: %d entries outside %s/: %s" % (len(escaping), base, escaping[:3]))
        return 1
    if len(flagged) != len(nonascii):
        print("  PROBLEM: some non-ASCII names are unflagged; Windows readers may mojibake them.")
        return 1
    if odd:
        print("  PROBLEM: build output or .beads state got in: %s" % odd[:3])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
