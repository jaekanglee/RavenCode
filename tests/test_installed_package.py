"""wheel을 레포 밖 임시 환경에 설치해 CLI·API·MCP를 실행한다.

RAVEN_TEST_WHEEL=<wheel>일 때만 돈다. RAVEN_TEST_PYTHON으로 설치할 Python을 바꾼다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WHEEL = os.environ.get("RAVEN_TEST_WHEEL")

pytestmark = pytest.mark.skipif(not WHEEL, reason="RAVEN_TEST_WHEEL 없음")

VERSION = re.search(
    r'^__version__\s*=\s*"([^"]+)"', (ROOT / "raven" / "__init__.py").read_text(encoding="utf-8"), re.MULTILINE
).group(1)


@pytest.fixture(scope="session")
def venv(tmp_path_factory: pytest.TempPathFactory) -> Path:
    uv = shutil.which("uv")
    assert uv, "uv 필요"
    target = tmp_path_factory.mktemp("installed") / "venv"
    python = os.environ.get("RAVEN_TEST_PYTHON") or sys._base_executable
    subprocess.run([uv, "venv", "--python", python, str(target)], check=True, capture_output=True)
    subprocess.run(
        [uv, "pip", "install", "--python", str(target / "bin" / "python"), str(Path(WHEEL).resolve())],
        check=True, capture_output=True,
    )
    return target


class Install:
    """설치본 하나와, 그 설치본이 볼 임시 HOME·vault 루트."""

    def __init__(self, venv: Path, tmp_path: Path) -> None:
        self.venv = venv
        self.home = tmp_path / "home"
        self.vaults = tmp_path / "vaults"
        self.work = tmp_path / "work"
        for folder in (self.home, self.vaults, self.work):
            folder.mkdir()
        self.env = {
            "HOME": str(self.home),
            "WIKI_VAULTS_DIR": str(self.vaults),
            "PATH": f"{venv / 'bin'}{os.pathsep}/usr/bin{os.pathsep}/bin",
            "LANG": "en_US.UTF-8",
        }

    def command(self, name: str) -> str:
        path = self.venv / "bin" / name
        assert path.exists(), f"설치본에 {name} 명령이 없다"
        return str(path)

    def run(self, *argv: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.command(argv[0]), *argv[1:]], cwd=self.work, env=self.env,
            capture_output=True, text=True, timeout=120,
        )

    def ok(self, *argv: str) -> str:
        result = self.run(*argv)
        assert result.returncode == 0, f"{argv}: {result.stdout}{result.stderr}"
        return result.stdout

    @property
    def vault(self) -> Path:
        return self.vaults / "demo"

    def make_vault(self) -> None:
        self.ok("raven", "vault", "create", "demo", str(self.vault))
        self.ok("raven", "page", "new", "alpha", "--title", "Alpha", "--vault", "demo")
        self.ok("raven", "page", "new", "beta", "--title", "Beta", "--vault", "demo")

    def token(self) -> str:
        return re.search(r"^\s+(\S{20,})\s*$", self.ok("raven", "mcp", "token", "add", "tc"), re.MULTILINE).group(1)

    def package_files(self) -> set[str]:
        site = next((self.venv / "lib").glob("python*/site-packages"))
        return {
            str(p.relative_to(self.venv)) for p in site.rglob("*")
            if "__pycache__" not in p.parts
        } | {p.name for p in (self.venv / "lib").iterdir()}


@pytest.fixture
def installed(venv: Path, tmp_path: Path) -> Install:
    return Install(venv, tmp_path)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _request(url: str, *, token: str | None = None, data: bytes | None = None,
             headers: dict | None = None, method: str | None = None):
    headers = dict(headers or {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read().decode("utf-8")


@contextmanager
def _server(install: Install, command: str, *args: str):
    port = _free_port()
    executable = install.command(command)
    log = install.work / f"{command}.log"
    with log.open("w") as stream:
        process = subprocess.Popen(
            [executable, *args, "--port", str(port)], cwd=install.work, env=install.env,
            stdout=stream, stderr=stream,
        )
    try:
        deadline = time.time() + 60
        while time.time() < deadline:
            assert process.poll() is None, log.read_text()
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise AssertionError(f"{command}가 뜨지 않았다: {log.read_text()}")
        yield f"http://127.0.0.1:{port}"
    finally:
        process.terminate()
        process.wait(timeout=30)


# ────────────────────────── CLI ──────────────────────────


def _incremental_build(install: Install) -> str:
    code = (
        "from raven.core import db_module; from raven.core.vault import resolve_active_vault;"
        "r = db_module.build_db(resolve_active_vault('demo'), incremental=True);"
        "assert r['ok'], r; print('mode=' + r['mode'])"
    )
    return install.ok("python", "-c", code)


def test_cli_creates_indexes_and_rebuilds_incrementally(installed: Install) -> None:
    assert installed.ok("raven", "--version").strip() == f"raven {VERSION}"
    installed.make_vault()
    installed.ok("raven", "build", "--vault", "demo")
    with sqlite3.connect(installed.vault / "wiki.db") as db:
        slugs = {row[0] for row in db.execute("SELECT slug FROM pages")}
    assert {"content/alpha", "content/beta"} <= slugs
    page = installed.vault / "content" / "alpha.md"
    page.write_text(page.read_text(encoding="utf-8") + "\n덧붙인 줄\n", encoding="utf-8")

    assert "mode=incremental" in _incremental_build(installed)


def test_cli_export_with_out_dir(installed: Install, tmp_path: Path) -> None:
    installed.make_vault()
    installed.ok("raven", "build", "--vault", "demo")
    out = tmp_path / "export"

    installed.ok("raven", "export", "--vault", "demo", "--out", str(out))

    slugs = {p["slug"] for p in json.loads((out / "index.json").read_text(encoding="utf-8"))}
    assert {"content/alpha", "content/beta"} <= slugs


def test_cli_export_without_out_dir_is_refused(installed: Install) -> None:
    installed.make_vault()
    installed.ok("raven", "build", "--vault", "demo")
    before = installed.package_files()

    result = installed.run("raven", "export", "--vault", "demo")

    assert result.returncode != 0
    assert "--out" in result.stdout + result.stderr
    assert installed.package_files() == before


def _gate(installed: Install) -> subprocess.CompletedProcess[str]:
    return installed.run("raven", "note", "gate", "--project", "demo-notes", "--vault", str(installed.vault))


def test_cli_note_gate_passes(installed: Install) -> None:
    decisions = installed.vault / "content" / "demo-notes" / "decisions"
    decisions.mkdir(parents=True)
    (decisions / "one.md").write_text("x", encoding="utf-8")

    result = _gate(installed)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout


def test_cli_note_gate_fails_without_writes(installed: Install) -> None:
    (installed.vault / "content").mkdir(parents=True)

    result = _gate(installed)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "FAIL" in result.stdout


# ────────────────────────── API ──────────────────────────


def test_api_serves_dashboard(installed: Install) -> None:
    installed.make_vault()
    with _server(installed, "raven-api") as base:
        status, _, html = _request(f"{base}/")
        assert status == 200, html
        assert "<div id=\"root\">" in html
        script = re.search(r'src="(/assets/[^"]+\.js)"', html).group(1)
        assert _request(base + script)[0] == 200
        status, _, deep = _request(f"{base}/page/x/y")
        assert (status, deep) == (200, html)


def test_api_requires_token(installed: Install) -> None:
    installed.make_vault()
    with _server(installed, "raven-api") as base:
        assert _request(f"{base}/api/vaults")[0] == 401
        status, _, body = _request(f"{base}/api/vaults", token=installed.token())
        assert status == 200, body
        assert '"demo"' in body


def test_api_export_without_out_dir_is_rejected(installed: Install) -> None:
    installed.make_vault()
    installed.ok("raven", "build", "--vault", "demo")
    with _server(installed, "raven-api") as base:
        token = installed.token()
        before = installed.package_files()

        status, _, body = _request(f"{base}/api/vaults/demo/export", token=token, method="POST", data=b"")

        assert status == 400, body
        assert "out_dir" in body
        assert installed.package_files() == before


# ────────────────────────── MCP ──────────────────────────

_INITIALIZE = {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {},
               "clientInfo": {"name": "tc", "version": "1"}},
}
_INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
_LIST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}


def test_mcp_stdio_lists_tools_and_reads_a_page(installed: Install) -> None:
    installed.make_vault()
    installed.ok("raven", "build", "--vault", "demo")
    call = {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "wiki_get_page", "arguments": {"vault": "demo", "slug": "content/alpha"}}}
    process = subprocess.Popen(
        [installed.command("raven-mcp")], cwd=installed.work, env=installed.env, text=True,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )

    def exchange(message: dict) -> dict:
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()
        while True:
            line = process.stdout.readline()
            assert line, "MCP 서버가 응답 없이 끝났다"
            reply = json.loads(line)
            if reply.get("id") == message["id"]:
                return reply

    try:
        exchange(_INITIALIZE)
        process.stdin.write(json.dumps(_INITIALIZED) + "\n")
        tools = [t["name"] for t in exchange(_LIST)["result"]["tools"]]
        assert "wiki_get_page" in tools
        page = json.dumps(exchange(call)["result"], ensure_ascii=False)
        assert "Alpha" in page
    finally:
        process.terminate()
        process.wait(timeout=30)


def _rpc(url: str, message: dict, *, token: str | None = None, session: str | None = None):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if session:
        headers["mcp-session-id"] = session
    return _request(url, token=token, data=json.dumps(message).encode(), headers=headers, method="POST")


def test_mcp_http_lists_tools_with_token(installed: Install) -> None:
    installed.make_vault()
    with _server(installed, "raven-mcp", "--transport", "http") as base:
        token = installed.token()
        status, headers, body = _rpc(f"{base}/mcp", _INITIALIZE, token=token)
        assert status == 200, body
        session = {k.lower(): v for k, v in headers.items()}.get("mcp-session-id")
        _rpc(f"{base}/mcp", _INITIALIZED, token=token, session=session)
        status, _, body = _rpc(f"{base}/mcp", _LIST, token=token, session=session)
        assert status == 200, body
        assert '"wiki_get_page"' in body


def test_mcp_http_rejects_requests_without_token(installed: Install) -> None:
    installed.make_vault()
    with _server(installed, "raven-mcp", "--transport", "http") as base:
        assert _rpc(f"{base}/mcp", _INITIALIZE)[0] == 401
        assert _request(f"{base}/healthz")[0] == 200
