"""Tests for tools/ci/check_workflows.py (offline workflow checks)."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "tools" / "ci" / "check_workflows.py"

GOOD = """
name: t
on:
  workflow_dispatch:
    inputs:
      flag: {type: boolean, default: false}
permissions:
  contents: read
defaults:
  run:
    shell: bash
jobs:
  a:
    runs-on: ubuntu-latest
    outputs:
      v: ${{ steps.ver.outputs.v }}
    steps:
      - id: ver
        run: echo "v=1" >> "$GITHUB_OUTPUT"
      - if: ${{ inputs.flag }}
        run: make | tee log.txt
  b:
    needs: a
    runs-on: ubuntu-latest
    steps:
      - run: echo "${{ needs.a.outputs.v }}"
"""


def check(tmp_path, text, *extra):
    wf = tmp_path / "wf.yml"
    wf.write_text(text)
    return subprocess.run([sys.executable, str(CHECK), "--root", str(tmp_path), *extra, str(wf)],
                          capture_output=True, text=True)


def test_good_workflow_passes(tmp_path):
    r = check(tmp_path, GOOD, "--require-dispatch")
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("old,new,message", [
    ("- id: ver\n", "- name: Checkout (full: history)\n        id: ver\n", "yaml"),
    ("needs: a", "needs: c", "needs unknown job"),
    ("steps.ver.outputs.v", "steps.nope.outputs.v", "steps.nope"),
    ("needs.a.outputs.v", "needs.x.outputs.v", "needs.x"),
    ("inputs.flag", "inputs.other", "input 'other'"),
    ('echo "v=1"', 'if then "v=1"', "bash syntax"),
    ("defaults:\n  run:\n    shell: bash\n", "", "without pipefail"),
    ("workflow_dispatch:", "push:", "no workflow_dispatch"),
])
def test_defects_are_reported(tmp_path, old, new, message):
    assert old in GOOD
    r = check(tmp_path, GOOD.replace(old, new, 1), "--require-dispatch")
    assert r.returncode == 1
    assert message in r.stdout, r.stdout


def test_repository_workflows_pass():
    files = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
    r = subprocess.run([sys.executable, str(CHECK), "--root", str(ROOT), *map(str, files)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
