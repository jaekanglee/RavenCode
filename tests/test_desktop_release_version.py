"""`make desktop-release` 첫 단계(scripts/desktop-release-version.sh)의 재시도 계약.

배경: 스크립트가 커밋·태그를 먼저 만들고 push했다. push가 막히면(gh 활성 계정이
권한 없는 계정이라 403) 로컬에는 범프 커밋·태그가 남고, 다음 실행은 그 버전을
"현재"로 읽어 또 +1 했다 — 배포는 안 되고 버전만 0.3.8 → 0.3.9로 올라갔다.
임시 저장소 + bare 원격으로 실제 스크립트를 돌려 고정한다.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ("desktop-release-version.sh", "bump-desktop-version.sh")

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git 필요")


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
    )
    env.pop("VERSION", None)
    return env


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, env=_env(), check=True, capture_output=True, text=True
    ).stdout.strip()


def _run(repo: Path, version: str) -> subprocess.CompletedProcess[str]:
    env = _env() | {"VERSION": version}
    return subprocess.run(
        ["bash", "scripts/desktop-release-version.sh"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )


def _version(repo: Path) -> str:
    conf = repo / "desktop" / "src-tauri" / "tauri.conf.json"
    return json.loads(conf.read_text(encoding="utf-8"))["version"]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], env=_env(), check=True)
    subprocess.run(["git", "init", "-q", str(work)], env=_env(), check=True)

    (work / "scripts").mkdir()
    for name in SCRIPTS:
        shutil.copy(ROOT / "scripts" / name, work / "scripts" / name)
    src_tauri = work / "desktop" / "src-tauri"
    src_tauri.mkdir(parents=True)
    (src_tauri / "tauri.conf.json").write_text('{\n  "version": "0.1.0"\n}\n', encoding="utf-8")
    (src_tauri / "Cargo.toml").write_text(
        '[package]\nname = "raven-desktop"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    (src_tauri / "Cargo.lock").write_text(
        '[[package]]\nname = "raven-desktop"\nversion = "0.1.0"\n', encoding="utf-8"
    )

    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "init")
    _git(work, "remote", "add", "origin", str(remote))
    _git(work, "push", "-q", "origin", "HEAD")
    return work


def _remote_tags(repo: Path) -> str:
    return _git(repo, "ls-remote", "--tags", "origin")


def test_bump_commits_tags_and_pushes(repo: Path) -> None:
    result = _run(repo, "0.1.1")
    assert result.returncode == 0, result.stdout + result.stderr
    assert _version(repo) == "0.1.1"
    assert "refs/tags/v0.1.1" in _remote_tags(repo)


def test_push_denied_changes_nothing(repo: Path, tmp_path: Path) -> None:
    head = _git(repo, "rev-parse", "HEAD")
    _git(repo, "remote", "set-url", "origin", str(tmp_path / "missing.git"))

    result = _run(repo, "0.1.1")

    assert result.returncode != 0
    assert "push 할 수 없어" in result.stdout
    assert _version(repo) == "0.1.0"
    assert _git(repo, "rev-parse", "HEAD") == head
    assert _git(repo, "tag", "-l") == ""


def test_unpushed_tag_resumes_without_bump(repo: Path) -> None:
    # 지난 실행이 커밋·태그까지 만들고 push에서 멈춘 상태를 재현한다.
    subprocess.run(
        ["bash", "scripts/bump-desktop-version.sh", "0.1.1"],
        cwd=repo, env=_env() | {"RAVEN_RELEASE_FLOW": "1"}, check=True, capture_output=True,
    )
    _git(repo, "commit", "-q", "-am", "chore(desktop): v0.1.1")
    _git(repo, "tag", "-a", "v0.1.1", "-m", "Raven v0.1.1")
    assert "v0.1.1" not in _remote_tags(repo)

    result = _run(repo, "0.1.1")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "로컬에만 있습니다" in result.stdout
    assert _version(repo) == "0.1.1"
    assert "refs/tags/v0.1.1" in _remote_tags(repo)
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    remote_head = _git(repo, "ls-remote", "origin", f"refs/heads/{branch}").split()[0]
    assert remote_head == _git(repo, "rev-parse", "HEAD")
