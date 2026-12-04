#!/usr/bin/env python3
"""Deterministic version for the experimental four-mic XMOS builds.

The version is derived from the commit being built, never typed by hand:

    <base>-dev.<N>    N = number of commits from the anchor to HEAD (1..99)

so every commit on the development branch has its own version, the version
increases along the branch, and the five bytes the XMOS reports over SPI
(DFU GET_VERSION: major, minor, patch, pre-release index, counter) identify
which build is flashed. Counters 1..99 stay clear of upstream's tracked dev
builds, which start at 100 (versioning.py DEV_COUNTER_START).

Usage:
    four_mic_version.py              print the version
    four_mic_version.py --write      also write firmware_version.txt and
                                     git_describe.txt (CI, before building)
    four_mic_version.py --json       print version, bytes, commit, describe
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONF = Path(__file__).with_name("four_mic_version.txt")
PRE_RELEASES = ["none", "alpha", "beta", "rc", "dev"]   # versioning.py order


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def read_conf():
    conf = {}
    for line in CONF.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            key, _, value = line.partition("=")
            conf[key.strip()] = value.strip()
    if not re.fullmatch(r"v\d+\.\d+\.\d+", conf.get("base", "")):
        sys.exit(f"{CONF}: base must look like v1.2.3")
    if not re.fullmatch(r"[0-9a-f]{40}", conf.get("anchor", "")):
        sys.exit(f"{CONF}: anchor must be a full commit SHA")
    return conf


def compute(allow_dirty=False):
    conf = read_conf()
    anchor = conf["anchor"]
    try:
        git("merge-base", "--is-ancestor", anchor, "HEAD")
    except subprocess.CalledProcessError:
        sys.exit(f"anchor {anchor} is not an ancestor of HEAD (shallow clone? use fetch-depth: 0)")
    count = int(git("rev-list", "--count", f"{anchor}..HEAD"))
    if not 1 <= count <= 99:
        sys.exit(f"{count} commits since the anchor: outside 1..99, move the anchor in {CONF.name}")
    dirty = bool(git("status", "--porcelain", "--untracked-files=no"))
    if dirty and not allow_dirty:
        sys.exit("working tree has uncommitted changes: the version would not identify the source")
    major, minor, patch = (int(x) for x in conf["base"][1:].split("."))
    version = f"{conf['base']}-dev.{count}"
    return {
        "version": version,
        "version_bytes": [major, minor, patch, PRE_RELEASES.index("dev"), count],
        "commit": git("rev-parse", "HEAD"),
        "git_describe": git("describe", "--always", "--dirty"),
        "anchor": anchor,
        "dirty": dirty,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true", help="write firmware_version.txt and git_describe.txt")
    ap.add_argument("--json", action="store_true", help="print all fields as JSON")
    ap.add_argument("--allow-dirty", action="store_true", help="local throwaway builds only")
    args = ap.parse_args()
    info = compute(args.allow_dirty)
    if args.write:
        # git describe is taken before these files dirty the tree.
        (ROOT / "git_describe.txt").write_text(info["git_describe"] + "\n")
        (ROOT / "firmware_version.txt").write_text(info["version"] + "\n")
    print(json.dumps(info, indent=2) if args.json else info["version"])


if __name__ == "__main__":
    main()
