"""Tests for tools/ci/four_mic_version.py and tools/ci/stage_four_mic_artifacts.py.

They run on a throwaway git repository and synthetic build outputs created in
pytest's tmp_path; nothing here is a real firmware image.
"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VERSION_PY = ROOT / "tools" / "ci" / "four_mic_version.py"
STAGE_PY = ROOT / "tools" / "ci" / "stage_four_mic_artifacts.py"
TARGET = "satellite1_firmware_fixed_delay_4mic_bf"


def run(*cmd, cwd=None, check=True):
    return subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, check=check)


@pytest.fixture
def repo(tmp_path):
    """A repo laid out like Satellite1-XMOS with an anchor commit and three more."""
    r = tmp_path / "repo"
    (r / "tools" / "ci").mkdir(parents=True)
    shutil.copy(VERSION_PY, r / "tools" / "ci" / VERSION_PY.name)
    run("git", "init", "-q", "-b", "main", cwd=r)
    run("git", "config", "user.email", "t@example.invalid", cwd=r)
    run("git", "config", "user.name", "t", cwd=r)
    (r / "a.txt").write_text("0")
    run("git", "add", "-A", cwd=r)
    run("git", "commit", "-qm", "anchor", cwd=r)
    anchor = run("git", "rev-parse", "HEAD", cwd=r).stdout.strip()
    (r / "tools" / "ci" / "four_mic_version.txt").write_text(f"base = v1.1.0\nanchor = {anchor}\n")
    for i in range(3):
        (r / "a.txt").write_text(str(i + 1))
        run("git", "add", "-A", cwd=r)
        run("git", "commit", "-qm", f"c{i}", cwd=r)
    return r


def version_json(repo, *extra):
    out = run(sys.executable, repo / "tools" / "ci" / VERSION_PY.name, "--json", *extra, cwd=repo)
    return json.loads(out.stdout)


def test_version_counts_commits_since_anchor(repo):
    info = version_json(repo)
    assert info["version"] == "v1.1.0-dev.3"
    assert info["version_bytes"] == [1, 1, 0, 4, 3]       # 4 = "dev" in versioning.py
    assert info["commit"] == run("git", "rev-parse", "HEAD", cwd=repo).stdout.strip()
    assert info["dirty"] is False


def test_version_refuses_dirty_tree(repo):
    (repo / "a.txt").write_text("dirty")
    res = run(sys.executable, repo / "tools" / "ci" / VERSION_PY.name, cwd=repo, check=False)
    assert res.returncode != 0 and "uncommitted" in res.stderr


def test_version_write_files_and_describe_is_clean(repo):
    run(sys.executable, repo / "tools" / "ci" / VERSION_PY.name, "--write", cwd=repo)
    assert (repo / "firmware_version.txt").read_text().strip() == "v1.1.0-dev.3"
    assert "-dirty" not in (repo / "git_describe.txt").read_text()


def test_version_refuses_unrelated_anchor(repo, tmp_path):
    conf = repo / "tools" / "ci" / "four_mic_version.txt"
    conf.write_text("base = v1.1.0\nanchor = " + "1" * 40 + "\n")
    run("git", "commit", "-qam", "bad anchor", cwd=repo)
    res = run(sys.executable, repo / "tools" / "ci" / VERSION_PY.name, cwd=repo, check=False)
    assert res.returncode != 0 and "ancestor" in res.stderr


def fake_build(tmp_path, info, describe_in_xe=True, bad_md5=False):
    dist = tmp_path / "dist"
    dist.mkdir()
    payload = b"\x00synthetic test bytes\x00" + (info["git_describe"].encode() if describe_in_xe else b"")
    (dist / f"{TARGET}.xe").write_bytes(payload)
    for kind in ("factory", "upgrade"):
        data = f"{kind} synthetic test image".encode()
        (dist / f"{TARGET}.{kind}.bin").write_bytes(data)
        md5 = hashlib.md5(data).hexdigest()
        (dist / f"{TARGET}.{kind}.md5").write_text(("0" * 32 if bad_md5 and kind == "factory" else md5) + "\n")
    b = info["version_bytes"]
    header = tmp_path / "version.h"
    header.write_text(
        f"#define APP_VERSION_MAJOR {b[0]}\n#define APP_VERSION_MINOR {b[1]}\n#define APP_VERSION_PATCH {b[2]}\n"
        f"#define APP_VERSION_PRERELEASE {b[3]}\n#define APP_VERSION_COUNTER {b[4]}\n"
        f"#define APP_VERSION_GIT \"{info['git_describe']}\"\n")
    log = tmp_path / "build.log"
    log.write_text(
        f"[100%] Linking CXX executable tile0_{TARGET}.xe\n"
        "Constraint check for tile[0]:\n"
        "  Cores available:            8,   used:          8 .  OKAY\n"
        "  Timers available:          10,   used:          9 .  OKAY\n"
        "  Chanends available:        32,   used:         27 .  OKAY\n"
        "  Memory available:       524288,   used:     412000 .  OKAY\n"
        "    (Stack: 9000, Code: 200000, Data: 203000)\n"
        "Constraints checks PASSED.\n")
    vi = tmp_path / "version.json"
    vi.write_text(json.dumps(info))
    return dist, header, log, vi


def stage(tmp_path, dist, header, log, vi, check=True):
    return run(sys.executable, STAGE_PY, "--dist", dist, "--out", tmp_path / "release", "--version-info", vi,
               "--version-header", header, "--build-log", log, "--targets", TARGET, check=check)


def test_stage_consistent_names_checksums_manifest(repo, tmp_path):
    info = version_json(repo)
    dist, header, log, vi = fake_build(tmp_path, info)
    stage(tmp_path, dist, header, log, vi)
    rel = tmp_path / "release"
    manifest = json.loads((rel / "build-manifest.json").read_text())
    assert manifest["version"] == "v1.1.0-dev.3" and manifest["commit"] == info["commit"]
    fac = manifest["variants"][TARGET]["files"]["factory"]
    assert fac["name"] == f"{TARGET}-v1.1.0-dev.3-{info['commit'][:7]}.factory.bin"
    data = (rel / fac["name"]).read_bytes()
    assert fac["md5"] == hashlib.md5(data).hexdigest() == (rel / (fac["name"][:-4] + ".md5")).read_text().strip()
    assert fac["sha256"] == hashlib.sha256(data).hexdigest()
    snippet = (rel / f"{TARGET}-v1.1.0-dev.3.esphome.yaml").read_text()
    assert 'xmos_fw_version: "v1.1.0-dev.3"' in snippet and fac["name"] in snippet
    res = manifest["variants"][TARGET]["resources"]["tile[0]"]
    assert res["cores"] == {"available": 8, "used": 8, "status": "OKAY"} and res["stack_bytes"] == 9000
    sums = (rel / "SHA256SUMS").read_text()
    assert fac["sha256"] in sums


def test_stage_rejects_wrong_md5(repo, tmp_path):
    info = version_json(repo)
    res = stage(tmp_path, *fake_build(tmp_path, info, bad_md5=True), check=False)
    assert res.returncode != 0 and "does not match" in res.stderr


def test_stage_rejects_version_header_mismatch(repo, tmp_path):
    info = version_json(repo)
    dist, header, log, vi = fake_build(tmp_path, info)
    header.write_text(header.read_text().replace("APP_VERSION_COUNTER 3", "APP_VERSION_COUNTER 4"))
    res = stage(tmp_path, dist, header, log, vi, check=False)
    assert res.returncode != 0 and "version.h bytes" in res.stderr


def test_stage_rejects_image_without_commit(repo, tmp_path):
    info = version_json(repo)
    res = stage(tmp_path, *fake_build(tmp_path, info, describe_in_xe=False), check=False)
    assert res.returncode != 0 and "not found" in res.stderr


def test_versioning_py_reads_the_same_bytes(repo):
    """versioning.py (which writes version.h in the firmware build) must parse
    the computed version into the same five bytes the manifest records."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("fw_versioning", ROOT / "satellite-xmos-firmware" / "versioning.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    info = version_json(repo)
    v = mod.XMOSVersion.from_string(info["version"])
    assert [v.major, v.minor, v.patch, v.pre_release, v.pre_counter] == info["version_bytes"]
    assert str(v) == info["version"]
