"""보조 스크립트에 특정 프로젝트·볼트 이름이 박혀 있지 않아야 한다."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _run(argv: list[str], home: Path) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in ("WIKI_VAULT", "RAVEN_VAULTS_DIR")}
    env["HOME"] = str(home)
    env["PYTHONPATH"] = str(ROOT)
    return subprocess.run(
        [sys.executable, *argv], cwd=home, env=env, capture_output=True, text=True, timeout=60
    )


@pytest.mark.parametrize("project", ["../outside", ""])
def test_note_gate_rejects_path_like_project(tmp_path: Path, project: str) -> None:
    vault = tmp_path / "vault"
    # content/ 밖에도 셀 수 있는 글을 둔다 — 이름이 그대로 경로가 되면 PASS가 난다.
    for folder in (vault / "outside" / "decisions", vault / "content" / "decisions"):
        folder.mkdir(parents=True)
        (folder / "x.md").write_text("x", encoding="utf-8")

    result = _run(
        ["-m", "raven.cli", "note", "gate", "--project", project, "--vault", str(vault)], tmp_path
    )

    assert result.returncode == 2, result.stdout + result.stderr
    assert "PASS" not in result.stdout


def test_auto_log_reports_only_projects_with_a_journal_folder(tmp_path: Path) -> None:
    content = tmp_path / "vault" / "content"
    (content / "alpha" / "journal").mkdir(parents=True)
    (content / "alpha" / "journal" / f"{date.today().isoformat()}.md").write_text("x", encoding="utf-8")
    (content / "beta" / "journal").mkdir(parents=True)
    (content / "gamma").mkdir()

    result = _run([str(ROOT / "scripts" / "auto_log.py"), str(tmp_path / "vault")], tmp_path)

    assert result.returncode == 1, result.stdout + result.stderr
    missing = [line.strip() for line in result.stdout.splitlines() if line.strip().startswith("- content/")]
    assert missing == [f"- content/beta/journal/{date.today().isoformat()}.md"], result.stdout


def test_fix_broken_relative_links_requires_vault_argument(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    before = sorted(home.rglob("*"))

    result = _run([str(ROOT / "scripts" / "fix_broken_relative_links.py")], home)

    assert result.returncode == 2, result.stdout + result.stderr
    assert "usage" in (result.stdout + result.stderr).lower()
    assert sorted(home.rglob("*")) == before
