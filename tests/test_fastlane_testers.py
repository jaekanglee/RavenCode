"""Fastfile dev 레인은 테스터 메일 기본값을 갖지 않는다 (배포 함수는 가짜)."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FASTFILE = ROOT / "mobile" / "fastlane" / "Fastfile"

_HARNESS = r'''
$lanes = {}
def default_platform(*); end
def platform(*) = yield
def desc(*); end
def lane(name, &block) = $lanes[name] = block
def gradle(**); end
def firebase_app_distribution(**options) = puts("TESTERS=#{options[:testers].inspect}")
load ARGV[0]
$lanes.fetch(:distribute_dev).call
'''


def _run_dev_lane(tmp_path: Path, testers: str | None) -> str:
    if shutil.which("ruby") is None:
        pytest.skip("ruby 없음")
    # 레인이 ../androidApp/version.properties를 고쳐 쓰므로 임시 폴더에서 돈다.
    (tmp_path / "androidApp").mkdir()
    (tmp_path / "androidApp" / "version.properties").write_text("devBuildNumber=1\n", encoding="utf-8")
    cwd = tmp_path / "fastlane"
    cwd.mkdir()
    harness = tmp_path / "harness.rb"
    harness.write_text(_HARNESS, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "RAVEN_FASTLANE_TESTERS"}
    if testers is not None:
        env["RAVEN_FASTLANE_TESTERS"] = testers
    result = subprocess.run(
        ["ruby", str(harness), str(FASTFILE)],
        cwd=cwd, env=env, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return next(line for line in result.stdout.splitlines() if line.startswith("TESTERS="))


def test_dev_lane_has_no_default_testers(tmp_path: Path) -> None:
    assert _run_dev_lane(tmp_path, None) in ("TESTERS=nil", 'TESTERS=""')


def test_dev_lane_passes_testers_from_environment(tmp_path: Path) -> None:
    assert _run_dev_lane(tmp_path, "tester@example.com") == 'TESTERS="tester@example.com"'
