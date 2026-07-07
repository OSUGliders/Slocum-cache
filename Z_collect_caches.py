#!/usr/bin/env python3
"""Collect Slocum glider cache files from every deployment into this directory.

This script lives in  ~/grg/slocum-raw/cache/  and gathers a single, de-duplicated
master set of cache files found in the sibling deployment directories (../2*).

A cache file is identified by its **CRC** -- the 8-hex-character basename that Slocum
tools use to look it up.  The same CRC can appear in three on-disk forms:

    <crc>.cac   plain-text cache (preferred)
    <crc>       no suffix, also plain-text / uncompressed
    <crc>.ccc   TWR-compressed cache

For each distinct CRC we keep exactly one copy here, choosing the source by this
preference order:  .cac  >  no-suffix (uncompressed)  >  .ccc .

    * .cac and no-suffix sources are plain text, so they are written as <crc>.cac.
    * A CRC that exists ONLY as .ccc is copied in as-is (<crc>.ccc): we capture the
      CRC but do not decompress it (use /usr/local/bin/decompressTWR if a .cac is
      ever needed).

If a CRC is already present in this directory (as .cac, .ccc, or no suffix) it is
left untouched -- runs are idempotent.

Cross-check: for the readable (plain-text) sources of a CRC we compare the
active-sensor records -- lines starting with "s: T" -- ignoring the THIRD column
(the global sensor index, which shifts with the glider's masterdata table).  CR is
stripped and whitespace collapsed.  A CRC whose readable sources disagree under this
filter is reported as a conflict.

Usage:
    ./Z_collect_caches.py            # collect
    ./Z_collect_caches.py --dry-run  # report only, copy nothing
    ./Z_collect_caches.py --verbose  # list every action

Authors:
    Pat Welch <pat@mousebrains.com>
    Claude Opus-4.8(1M)-xhigh
"""

__author__ = "Pat Welch <pat@mousebrains.com>"
__credits__ = ["Pat Welch", "Claude Opus-4.8(1M)-xhigh"]

import argparse
import glob
import os
import re
import shutil
import sys
from collections import defaultdict

DEST_DIR = os.path.dirname(os.path.abspath(__file__))

CAC, CCC = ".cac", ".ccc"
HEX8 = re.compile(r"^[0-9a-f]{8}$")

# Source kinds and their preference (lower value = preferred).
KIND_CAC, KIND_RAW, KIND_CCC = "cac", "raw", "ccc"
PRIORITY = {KIND_CAC: 0, KIND_RAW: 1, KIND_CCC: 2}


def classify(path):
    """Return the source kind for a path, or None if it is not a cache file."""
    name = os.path.basename(path).lower()
    if name.endswith(CAC):
        return KIND_CAC
    if name.endswith(CCC):
        return KIND_CCC
    if HEX8.match(name):
        return KIND_RAW
    return None


def crc_of(path):
    """CRC key: lowercased basename with any .cac/.ccc suffix removed."""
    name = os.path.basename(path).lower()
    if name.endswith(CAC) or name.endswith(CCC):
        name = name[:-4]
    return name


def st_signature(path):
    """Signature of the "s: T" records, dropping the 3rd column (global index).

    A cache line looks like:  s: T <gidx> <cidx> <size> <name> <units>
    Column 3 (<gidx>) is the sensor's index in the glider masterdata table and
    shifts between firmware versions even for an identical sensor set, so it is
    excluded.  CR is stripped and whitespace collapsed for an order-preserving,
    whitespace-insensitive comparison.
    """
    with open(path, "rb") as fh:
        text = fh.read().replace(b"\r", b"").decode("latin-1")
    sig_lines = []
    for line in text.split("\n"):
        if line.startswith("s: T"):
            cols = line.split()
            if len(cols) > 2:
                del cols[2]
            sig_lines.append(" ".join(cols))
    return "\n".join(sig_lines)


def find_deployments():
    """Deployment directories (named 2*).

    Works whether this script sits inside slocum-raw/ (deployments at ../2*) or in
    a standalone repo beside slocum-raw/ (deployments at ../slocum-raw/2*).
    """
    for pattern in (os.path.join(DEST_DIR, "..", "slocum-raw", "2*"),
                    os.path.join(DEST_DIR, "..", "2*")):
        dirs = sorted(d for d in glob.glob(pattern) if os.path.isdir(d))
        if dirs:
            return dirs
    return []


def find_sources(deployment):
    """Every cache file under a deployment.

    .cac and .ccc are recognised anywhere by extension; bare 8-hex (no-suffix)
    files are only taken when they live inside a directory named "cache" (any
    case), so unrelated hex-named files elsewhere are not swept in.
    """
    hits = []
    for root, _dirs, files in os.walk(deployment):
        in_cache_dir = os.path.basename(root).lower() == "cache"
        for name in files:
            path = os.path.join(root, name)
            kind = classify(path)
            if kind == KIND_RAW and not in_cache_dir:
                continue
            if kind is not None:
                hits.append(path)
    return hits


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true",
                        help="report what would happen but copy nothing")
    parser.add_argument("--verbose", action="store_true",
                        help="list every file copied and every skip")
    args = parser.parse_args()

    # CRCs already collected here (in any form) -- these are left untouched.
    present = set()
    for name in os.listdir(DEST_DIR):
        p = os.path.join(DEST_DIR, name)
        if os.path.isfile(p) and classify(p) is not None:
            present.add(crc_of(p))

    # Gather every source file grouped by CRC.
    groups = defaultdict(list)
    for deployment in find_deployments():
        for src in find_sources(deployment):
            groups[crc_of(src)].append(src)

    copied_cac = 0      # from .cac or no-suffix -> written as <crc>.cac
    copied_ccc = 0      # compressed-only -> written as <crc>.ccc
    already = 0
    conflicts = []

    for crc, paths in sorted(groups.items()):
        if crc in present:
            already += 1
            if args.verbose:
                print("have       {} (already in cache dir)".format(crc))
            continue

        # Cross-check readable sources of this CRC.
        readable = [p for p in paths if classify(p) in (KIND_CAC, KIND_RAW)]
        sigs = defaultdict(list)
        for p in readable:
            sigs[st_signature(p)].append(p)
        if len(sigs) > 1:
            conflicts.append((crc, dict(sigs)))
            print("CONFLICT   {}: readable sources disagree on s: T".format(crc))
            for variant, srcs in sigs.items():
                print("             variant {}...: {}".format(variant[:8] or "(empty)", srcs[0]))

        # Choose the best available source by preference.
        best = min(paths, key=lambda p: (PRIORITY[classify(p)], p))
        kind = classify(best)

        if kind in (KIND_CAC, KIND_RAW):
            dest = os.path.join(DEST_DIR, crc + CAC)
            copied_cac += 1
            label = "cac" if kind == KIND_CAC else "raw->cac"
        else:  # only a .ccc exists -- capture compressed, do not decompress
            dest = os.path.join(DEST_DIR, crc + CCC)
            copied_ccc += 1
            label = "ccc (compressed)"

        if not args.dry_run:
            shutil.copy2(best, dest)
        present.add(crc)
        if args.verbose:
            print("copy       {} [{}]  <- {}".format(os.path.basename(dest), label, best))

    verb = "would add" if args.dry_run else "added"
    print("")
    print("Deployments scanned      : {}".format(len(find_deployments())))
    print("Distinct CRCs seen       : {}".format(len(groups)))
    print("Already present (skipped): {}".format(already))
    print("{} as .cac (cac/raw) : {}".format(verb, copied_cac))
    print("{} as .ccc (only ccc): {}".format(verb, copied_ccc))
    print("Conflicts (s: T)         : {}".format(len(conflicts)))

    return 1 if conflicts else 0


if __name__ == "__main__":
    sys.exit(main())
