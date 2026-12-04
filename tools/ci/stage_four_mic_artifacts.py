#!/usr/bin/env python3
"""Stage the four-mic firmware build outputs with consistent identities.

Run after tools/ci/build_firmware.sh. For every built variant it

  * checks that the compiled version header matches the version computed by
    four_mic_version.py (bytes and git describe), and that the git describe
    string is embedded in the .xe,
  * checks each .md5 written by the build against the binary,
  * copies factory, upgrade and .xe images under versioned names
        <target>-<version>-<commit7>.<kind>.bin
    with a bare-hex .md5 (the format the ESPHome memory_flasher reads) and a
    .sha256 (sha256sum format) next to each,
  * extracts the XTC '-report' resource usage of each target from the build log,
  * writes an ESPHome memory_flasher snippet whose image_version, file names
    and MD5 come from the same build,
  * writes build-manifest.json and SHA256SUMS for everything staged.

Any inconsistency is an error: nothing is staged under a wrong name.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

KINDS = ("factory", "upgrade")


def digest(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def read_version_header(path):
    text = Path(path).read_text()
    fields = {}
    for key in ("MAJOR", "MINOR", "PATCH", "PRERELEASE", "COUNTER"):
        m = re.search(rf"#define APP_VERSION_{key} (\d+)", text)
        if not m:
            fail(f"{path}: APP_VERSION_{key} missing")
        fields[key] = int(m.group(1))
    m = re.search(r'#define APP_VERSION_GIT "(.*)"', text)
    describe = m.group(1) if m else ""
    return [fields[k] for k in ("MAJOR", "MINOR", "PATCH", "PRERELEASE", "COUNTER")], describe


def resource_report(log_text, target):
    """XTC '-report' constraint blocks for one target: the tile[t] block that
    follows the link of tile<t>_<target>.xe. Best effort: the raw build log is
    uploaded as well."""
    blocks = {}
    for t in (0, 1):
        idx = log_text.find(f"tile{t}_{target}.xe")
        if idx < 0:
            continue
        m = re.search(rf"(Constraint check for tile\[{t}\]:(?:\n[ \t]+\S.*)+)", log_text[idx: idx + 50000])
        if m:
            blocks[f"tile[{t}]"] = m.group(1)
    return blocks


def parse_constraints(blocks):
    """Numbers out of the XTC constraint blocks, per tile."""
    out = {}
    for tile, block in blocks.items():
        entry = out.setdefault(tile, {})
        for name in ("Cores", "Timers", "Chanends", "Memory"):
            m = re.search(rf"{name} available:\s*(\d+),\s*used:\s*(\d+)\s*\.\s*(\w+)", block)
            if m:
                entry[name.lower()] = {"available": int(m.group(1)), "used": int(m.group(2)), "status": m.group(3)}
        m = re.search(r"\(Stack: (\d+), Code: (\d+), Data: (\d+)\)", block)
        if m:
            entry["stack_bytes"], entry["code_bytes"], entry["data_bytes"] = (int(x) for x in m.groups())
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dist", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--version-info", required=True, type=Path, help="JSON from four_mic_version.py --json")
    ap.add_argument("--version-header", required=True, type=Path)
    ap.add_argument("--build-log", type=Path)
    ap.add_argument("--targets", required=True, nargs="+")
    ap.add_argument("--builder-image", default="")
    ap.add_argument("--cmake-cache", type=Path)
    args = ap.parse_args()

    info = json.loads(args.version_info.read_text())
    version, commit, describe = info["version"], info["commit"], info["git_describe"]
    vbytes, header_describe = read_version_header(args.version_header)
    if vbytes != info["version_bytes"]:
        fail(f"version.h bytes {vbytes} != computed {info['version_bytes']} ({version})")
    if header_describe != describe:
        fail(f"version.h git describe '{header_describe}' != '{describe}'")
    if info.get("dirty"):
        fail("source tree was dirty when the version was computed")

    log_text = args.build_log.read_text(errors="replace") if args.build_log and args.build_log.exists() else ""
    args.out.mkdir(parents=True, exist_ok=True)
    short = commit[:7]
    manifest = {
        "schema": 1,
        "version": version,
        "version_bytes": vbytes,
        "commit": commit,
        "git_describe": describe,
        "ref": os.environ.get("GITHUB_REF", ""),
        "repository": os.environ.get("GITHUB_REPOSITORY", ""),
        "run_url": (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
                    if os.environ.get("GITHUB_RUN_ID") else ""),
        "built_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "builder_image": args.builder_image,
        "cmake_options": [],
        "variants": {},
    }
    if args.cmake_cache and args.cmake_cache.exists():
        manifest["cmake_options"] = [l.strip() for l in args.cmake_cache.read_text().splitlines()
                                     if re.match(r"(SAT1_ARRAY_|ENABLE_ALL_FFVA_PIPELINES|CMAKE_BUILD_TYPE)", l)]

    sums = []
    for target in args.targets:
        entry = {"files": {}}
        xe = args.dist / f"{target}.xe"
        if not xe.exists():
            fail(f"{xe} missing: the build did not produce {target}")
        entry["describe_embedded"] = describe.encode() in xe.read_bytes()
        if not entry["describe_embedded"]:
            fail(f"git describe '{describe}' not found in {xe.name}: image does not carry the built commit")
        staged = {"xe": (xe, f"{target}-{version}-{short}.xe")}
        for kind in KINDS:
            b = args.dist / f"{target}.{kind}.bin"
            m = args.dist / f"{target}.{kind}.md5"
            if not b.exists() or not m.exists():
                fail(f"{b.name} / {m.name} missing")
            built_md5 = m.read_text().split()[0].strip().lower()
            if built_md5 != digest(b, "md5"):
                fail(f"{m.name} ({built_md5}) does not match {b.name}")
            staged[kind] = (b, f"{target}-{version}-{short}.{kind}.bin")
        for kind, (src, name) in staged.items():
            dst = args.out / name
            shutil.copyfile(src, dst)
            md5, sha = digest(dst, "md5"), digest(dst, "sha256")
            stem = name[:-4] if name.endswith(".bin") else name
            (args.out / f"{stem}.md5").write_text(md5 + "\n")
            (args.out / f"{name}.sha256").write_text(f"{sha}  {name}\n")
            entry["files"][kind] = {"name": name, "bytes": dst.stat().st_size, "md5": md5, "sha256": sha}
            sums.append(f"{sha}  {name}")
        blocks = resource_report(log_text, target)
        if blocks:
            report = "\n\n".join(blocks.values())
            (args.out / f"{target}-{version}.resources.txt").write_text(report + "\n")
            entry["resources"] = parse_constraints(blocks)
        else:
            entry["resources"] = None
        fac = entry["files"]["factory"]
        snippet = (
            f"# {target} {version} (commit {commit}), generated by CI from the same build.\n"
            f"# Copy {fac['name']} and {fac['name'][:-4]}.md5 into the xmos/ folder next to\n"
            f"# your device YAML. Factory image SHA-256: {fac['sha256']}\n"
            "substitutions:\n"
            f"  xmos_fw_version: \"{version}\"\n"
            "memory_flasher:\n"
            "  - id: !extend xflash\n"
            "    skip_version_check: true   # four-mic dev builds rank below the develop YAML's alpha.0 minimum\n"
            "    embed_flash_image:\n"
            "      image_version: ${xmos_fw_version}\n"
            f"      image_file: xmos/{fac['name']}\n"
            f"      md5_file: xmos/{fac['name'][:-4]}.md5\n"
        )
        (args.out / f"{target}-{version}.esphome.yaml").write_text(snippet)
        manifest["variants"][target] = entry

    (args.out / "build-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    sums.append(f"{digest(args.out / 'build-manifest.json', 'sha256')}  build-manifest.json")
    (args.out / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    print(json.dumps({t: {k: v['name'] for k, v in e['files'].items()} for t, e in manifest["variants"].items()}, indent=2))


if __name__ == "__main__":
    main()
