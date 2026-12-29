"""환경 템플릿은 네트워크 공개 범위(내부망 / Tailscale)로 구분한다."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LAN = ROOT / ".env.example.lan"
TAILSCALE = ROOT / ".env.example.tailscale"

# 옛 템플릿의 설정값 그대로. 이름만 바뀌고 값은 바뀌면 안 된다.
EXPECTED = {
    TAILSCALE: {
        "RAVEN_VAULTS_DIR": "${HOME}/Raven",
        "RAVEN_MCP_MODE": "admin",
        "RAVEN_MCP_HOST": "$(tailscale ip -4)",
        "RAVEN_DASHBOARD_HOST": "$(tailscale ip -4)",
        "RAVEN_MCP_TEAM_ENABLE": "false",
    },
    LAN: {
        "RAVEN_VAULTS_DIR": "${HOME}/Raven",
        "RAVEN_MCP_MODE": "admin",
        "RAVEN_MCP_HOST": "$(tailscale ip -4)",
        "RAVEN_DASHBOARD_HOST": "0.0.0.0",
        "RAVEN_MCP_TEAM_ENABLE": "true",
        "RAVEN_MCP_TEAM_MODE": "write",
        "RAVEN_MCP_TEAM_HOST": "0.0.0.0",
    },
}


def _settings(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            out[key] = value
    return out


@pytest.mark.parametrize("target", ["docker-build", "docker-up"])
def test_make_docker_creates_env_from_tailscale_template(tmp_path: Path, target: str) -> None:
    assert TAILSCALE.is_file(), ".env.example.tailscale 템플릿이 없다"
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy(ROOT / "Makefile", repo / "Makefile")
    for template in ROOT.glob(".env.example.*"):
        shutil.copy(template, repo / template.name)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    docker.chmod(0o755)

    result = subprocess.run(
        ["make", target],
        cwd=repo,
        env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert (repo / ".env").read_bytes() == TAILSCALE.read_bytes()


def test_template_settings_keep_old_values() -> None:
    assert LAN.is_file() and TAILSCALE.is_file(), "새 템플릿 파일이 없다"
    for path, expected in EXPECTED.items():
        assert _settings(path) == expected, path.name


def test_referenced_env_templates_exist() -> None:
    sources = [ROOT / "Makefile", ROOT / "raven.sh", ROOT / "_meta" / "setup-guide.md"]
    sources += sorted((ROOT / "install").glob("*.sh"))
    sources += sorted(ROOT.glob(".env.example.*"))
    names: set[str] = set()
    for source in sources:
        names.update(re.findall(r"\.env\.example\.[a-z]+", source.read_text(encoding="utf-8")))
    assert names, "템플릿 이름을 하나도 찾지 못했다"
    missing = sorted(n for n in names if not (ROOT / n).is_file())
    assert not missing, f"레포에 없는 템플릿 참조: {missing}"
