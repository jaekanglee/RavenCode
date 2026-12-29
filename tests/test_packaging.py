"""배포물(wheel·sdist) 메타데이터, 내용 검사기, 빌드 스크립트."""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from email.parser import Parser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts" / "check_package.py"
BUILD = ROOT / "scripts" / "build-package.sh"


def _version() -> str:
    text = (ROOT / "raven" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.MULTILINE).group(1)


# ────────────────────────── 메타데이터 ──────────────────────────


def test_package_metadata(tmp_path: Path) -> None:
    if shutil.which("uv") is None:
        pytest.skip("uv 없음")
    project = tmp_path / "project"
    (project / "raven").mkdir(parents=True)
    for rel in ("pyproject.toml", "requirements.txt", "README.md", "LICENSE", "raven/__init__.py"):
        if (ROOT / rel).is_file():
            shutil.copy(ROOT / rel, project / rel)
    out = tmp_path / "meta"
    out.mkdir()
    result = subprocess.run(
        [
            "uv", "run", "--no-project", "--with", "setuptools>=77", "python", "-c",
            "import sys; from setuptools import build_meta; "
            "build_meta.prepare_metadata_for_build_wheel(sys.argv[1])",
            str(out),
        ],
        cwd=project, capture_output=True, text=True, timeout=300,
    )
    assert result.returncode == 0, result.stderr
    info = next(out.glob("*.dist-info"))
    meta = Parser().parsestr((info / "METADATA").read_text(encoding="utf-8"))
    entry_points = (info / "entry_points.txt").read_text(encoding="utf-8")

    assert meta["Name"] == "ravenwiki"
    assert meta["Version"] == _version()
    assert meta["Requires-Python"] == ">=3.10"
    assert meta["License-Expression"] == "MIT"
    declared = [
        line.split("#")[0].strip()
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    norm = lambda spec: (re.match(r"[A-Za-z0-9_.\[\],-]+", spec).group().lower(),
                         sorted(re.sub(r"[\s()]", "", spec[re.match(r"[A-Za-z0-9_.\[\],-]+", spec).end():]).split(",")))
    assert sorted(map(norm, meta.get_all("Requires-Dist"))) == sorted(map(norm, declared))
    assert sorted(line for line in entry_points.splitlines() if "=" in line) == [
        "raven = raven.cli.__main__:main",
        "raven-api = raven.api.main:main",
        "raven-mcp = raven.mcp.cli:main",
    ]


# ────────────────────────── 검사기 ──────────────────────────

# 비밀값·개인 값처럼 보이는 문자열은 실행 시점에 조립한다 (소스에는 완성형이 없다).
FAKE_KEY = "AIza" + "Sy" + "Q" * 33
FAKE_MAIL = "someone" + "@" + "mail.test"


def _clean_files() -> dict[str, str]:
    """두 배포물에 공통으로 들어가는 허용 파일. 두 가지 예외를 포함한다."""
    return {
        "raven/__init__.py": "__version__ = '0.7.183'\n",
        "raven/core/templates/log.md": "# log\n",
        "raven/mcp/README.md": "# mcp\n",
        "raven/_bundled/scripts/build_db.py": "pass\n",
        "raven/_bundled/dashboard/dist/index.html": "<html></html>",
        "raven/_bundled/dashboard/dist/assets/index-Ab12cD34.js": 'const hint="/Users/username/Raven";',
        "raven/_bundled/THIRD_PARTY_NOTICES.txt": "lib 1.0\nCopyright (c) A <author@lib.test>\n",
    }


def _wheel(path: Path, extra: dict[str, str]) -> Path:
    info = f"ravenwiki-{_version()}.dist-info"
    files = _clean_files()
    for name in ("METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt", "licenses/LICENSE"):
        files[f"{info}/{name}"] = "x\n"
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in {**files, **extra}.items():
            archive.writestr(name, content)
    return path


def _sdist(path: Path, extra: dict[str, str]) -> Path:
    files = _clean_files()
    for name in ("PKG-INFO", "pyproject.toml", "README.md", "LICENSE", "requirements.txt",
                 "setup.cfg", "ravenwiki.egg-info/SOURCES.txt"):
        files[name] = "x\n"
    with tarfile.open(path, "w:gz") as archive:
        for name, content in {**files, **extra}.items():
            data = content.encode("utf-8")
            member = tarfile.TarInfo(f"ravenwiki-{_version()}/{name}")
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    return path


_MAKERS = {
    "wheel": lambda tmp, extra: _wheel(tmp / f"ravenwiki-{_version()}-py3-none-any.whl", extra),
    "sdist": lambda tmp, extra: _sdist(tmp / f"ravenwiki-{_version()}.tar.gz", extra),
}

# (파일 이름, 내용, 출력에 그대로 나오면 안 되는 값)
_BAD = {
    "vault-export": ("raven/_bundled/dashboard/dist/api/index.json", "[]", None),
    "dotenv": ("raven/.env", "A=1\n", None),
    "google-services": ("raven/google-services.json", "{}", None),
    "not-allowlisted": ("raven/core/memo.txt", "memo", None),
    "api-key": ("raven/config.py", f"KEY = '{FAKE_KEY}'\n", FAKE_KEY),
    "mac-home": ("raven/a.py", "P = '/Users/" + "someone/x'\n", None),
    "linux-home": ("raven/b.py", "P = '/home/" + "someone/x'\n", None),
    "email": ("raven/c.py", f"M = '{FAKE_MAIL}'\n", FAKE_MAIL),
}


def _check(archive: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CHECKER), str(archive)], capture_output=True, text=True, timeout=60
    )


@pytest.mark.parametrize("kind", sorted(_MAKERS))
@pytest.mark.parametrize("case", sorted(_BAD))
def test_checker_rejects(tmp_path: Path, kind: str, case: str) -> None:
    member, content, secret = _BAD[case]
    result = _check(_MAKERS[kind](tmp_path, {member: content}))
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert member in output
    if secret:
        assert secret not in output


@pytest.mark.parametrize("kind", sorted(_MAKERS))
def test_checker_accepts_clean_archive_with_the_two_exceptions(tmp_path: Path, kind: str) -> None:
    result = _check(_MAKERS[kind](tmp_path, {}))
    assert result.returncode == 0, result.stdout + result.stderr


# 사설·Tailscale 주소, 사용자 홈 경로, 새 비밀값 형식 (TC-39~TC-41)
_PRIVATE_HOSTS = (
    "100.70.1.2", "100.64.0.1", "100.100.100.101", "10.1.2.3", "172.16.0.5",
    "192.168.0.150", "fd7a:115c:a1e0::1", "myhost.example-tailnet.ts.net",
)
_USER = "some" + "one"
_HANGUL = "홍" + "길동"
_BS = chr(92)
# (파일 내용, 출력에 나오면 안 되는 사용자명)
_HOME_PATHS = {
    "hangul": ("/Users/" + _HANGUL + "/x", _HANGUL),
    "windows": ("C:" + _BS + "Users" + _BS + _USER + _BS + "x", _USER),
    "windows-escaped": ("C:" + _BS * 2 + "Users" + _BS * 2 + _USER + _BS * 2 + "x", _USER),
    "url-users": ("%2FUsers%2F" + _USER + "%2Fx", _USER),
    "url-home": ("%2Fhome%2F" + _USER + "%2Fx", _USER),
    "linux-username": ("/home/" + "username/x", None),
    # 예외는 사용자명 전체가 `username`일 때뿐이다.
    "at-suffix": ("/Users/" + "username@corp/x", "@corp"),
    "plus-suffix": ("/Users/" + "username+a/x", "+a/"),
    "space-suffix": ("/Users/" + "username kim/x", " kim"),
    # 겹치거나 이스케이프·인코딩이 섞인 구분자
    "double-slash": ("/Users//" + _USER + "/x", _USER),
    "url-mixed": ("%2FUsers/" + _USER + "/x", _USER),
    "json-escaped": (_BS + "/Users" + _BS + "/" + _USER, _USER),
}
_NEW_SECRETS = {
    "google-oauth": "GOCSPX-" + "a1B2" * 7,
    "slack-app": "xapp-" + "1-A0123456789-1234567890123-" + "ab12" * 16,
    "jwt": ".".join(("eyJ" + "hbGciOiJIUzI1NiJ9", "eyJ" + "zdWIiOiIxMjM0NTYifQ", "c2lnbmF0dXJl" * 3)),
}
_UNLISTED = (
    "raven/core/templates/my-private-note.md",
    "raven/_bundled/dashboard/dist/assets/vault.js",
)


def _assert_rejected(tmp_path: Path, kind: str, member: str, content: str, secret: str | None) -> str:
    result = _check(_MAKERS[kind](tmp_path, {member: content}))
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert member in output
    if secret:
        assert secret not in output
    return output


@pytest.mark.parametrize("kind", sorted(_MAKERS))
@pytest.mark.parametrize("value", _PRIVATE_HOSTS)
def test_checker_rejects_private_address(tmp_path: Path, kind: str, value: str) -> None:
    _assert_rejected(tmp_path, kind, "raven/d.py", f"HOST = '{value}'\n", value)


@pytest.mark.parametrize("kind", sorted(_MAKERS))
@pytest.mark.parametrize("case", sorted(_HOME_PATHS))
def test_checker_rejects_home_path(tmp_path: Path, kind: str, case: str) -> None:
    value, user = _HOME_PATHS[case]
    _assert_rejected(tmp_path, kind, "raven/e.py", f"P = r'{value}'\n", user)


@pytest.mark.parametrize("kind", sorted(_MAKERS))
@pytest.mark.parametrize("case", sorted(_NEW_SECRETS))
def test_checker_rejects_new_secret_format(tmp_path: Path, kind: str, case: str) -> None:
    value = _NEW_SECRETS[case]
    _assert_rejected(tmp_path, kind, "raven/f.py", f"S = '{value}'\n", value)


@pytest.mark.parametrize("kind", sorted(_MAKERS))
@pytest.mark.parametrize("member", _UNLISTED)
def test_checker_rejects_unlisted_template_and_asset(tmp_path: Path, kind: str, member: str) -> None:
    output = _assert_rejected(tmp_path, kind, member, "x\n", None)
    assert "허용 목록 밖" in output


@pytest.mark.parametrize("kind", sorted(_MAKERS))
def test_checker_accepts_tracked_templates_and_public_constants(tmp_path: Path, kind: str) -> None:
    templates = subprocess.run(
        ["git", "-c", "core.quotepath=false", "ls-files", "raven/core/templates/*.md"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert templates
    extra = {name: (ROOT / name).read_text(encoding="utf-8") for name in templates}
    allowed = (
        "100.64.0.0/10", "fd7a:115c:a1e0::/48", "100.100.100.100", "192.168.0.15", "127.0.0.1",
        "0.0.0.0", "8.8.8.8", "172.32.0.1", "100.128.0.1", "content/users/admin",
    )
    extra["raven/g.py"] = "".join(f"V = '{value}'\n" for value in allowed)
    result = _check(_MAKERS[kind](tmp_path, extra))
    assert result.returncode == 0, result.stdout + result.stderr


# ────────────────────────── 빌드 ──────────────────────────

# `.git`은 worktree에서는 파일이다 — 사본에 따라가면 사본의 git 명령이 원본 인덱스에 쓴다.
_SKIP_COPY = {".git", "node_modules", "target", "__pycache__", "tmp", "resources", ".env"}


def _copy_repo(destination: Path) -> Path:
    def ignore(folder: str, names: list[str]) -> set[str]:
        # 점 폴더(.venv, 로컬 도구 상태 등)는 빌드에 필요 없다.
        return {n for n in names if n in _SKIP_COPY or (n.startswith(".") and (Path(folder) / n).is_dir())}

    shutil.copytree(ROOT, destination, ignore=ignore)
    return destination


# 전역 git 설정(core.excludesfile 등)이 사본의 추적 상태를 바꾸지 않게 격리한다.
_GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def _git_env() -> dict[str, str]:
    # git hook 등에서 물려받은 저장소 지정 변수는 cwd·-C보다 우선한다 — 지운다.
    inherited = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    return {**{k: v for k, v in os.environ.items() if k not in inherited}, **_GIT_ENV}


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args], env=_git_env(),
        check=True, capture_output=True,
    )


def _git_repo(repo: Path) -> Path:
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    return repo


def _build(repo: Path, out: Path, path_prefix: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = _git_env()
    if path_prefix:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        ["bash", str(repo / "scripts" / "build-package.sh"), str(out)],
        cwd=repo, env=env, capture_output=True, text=True, timeout=900,
    )


def _fake_npm(tmp_path: Path) -> tuple[Path, Path]:
    """호출을 기록하고 실패하는 npm. (PATH에 넣을 폴더, 기록 파일)"""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "npm.log"
    npm = bin_dir / "npm"
    npm.write_text(f'#!/bin/sh\necho "npm $*" >> "{log}"\nexit 1\n', encoding="utf-8")
    npm.chmod(0o755)
    return bin_dir, log


def _members(archive: Path) -> dict[str, bytes]:
    if archive.suffix == ".whl":
        with zipfile.ZipFile(archive) as z:
            return {n: z.read(n) for n in z.namelist()}
    with tarfile.open(archive) as t:
        return {m.name: t.extractfile(m).read() for m in t.getmembers() if m.isfile()}


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_BUILD") != "1", reason="RAVEN_TEST_BUILD=1일 때만")
def test_build_script_never_ships_exported_vault_data(tmp_path: Path) -> None:
    assert BUILD.is_file(), "scripts/build-package.sh가 없다"
    repo = _git_repo(_copy_repo(tmp_path / "repo"))
    marker = "VAULT-MARKER-" + "7f3a9c"
    for folder in ("dashboard/public/api", "dashboard/dist/api"):
        (repo / folder).mkdir(parents=True, exist_ok=True)
        (repo / folder / "leak.json").write_text(f'{{"body": "{marker}"}}', encoding="utf-8")
    before = {p.relative_to(repo) for p in (repo / "raven").rglob("*")}
    out = tmp_path / "out"

    result = subprocess.run(
        ["bash", str(repo / "scripts" / "build-package.sh"), str(out)],
        cwd=repo, capture_output=True, text=True, timeout=900,
    )

    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    archives = sorted(out.iterdir())
    assert [a.name.endswith((".whl", ".tar.gz")) for a in archives] == [True, True], archives
    for archive in archives:
        leaked = [n for n, data in _members(archive).items() if marker.encode() in data or n.endswith("leak.json")]
        assert not leaked, f"{archive.name}: {leaked}"
    assert {p.relative_to(repo) for p in (repo / "raven").rglob("*")} == before


# ────────────────────────── 루트 pyproject의 부작용 ──────────────────────────


def test_raven_sh_uv_python_creates_no_project_files(tmp_path: Path) -> None:
    """scripts/.venv가 없으면 raven.sh는 `uv run python`을 쓴다 — 레포에 .venv·uv.lock이 생기면 안 된다."""
    if shutil.which("uv") is None:
        pytest.skip("uv 없음")
    command = re.search(r'PY="(uv [^"]+)"', (ROOT / "raven.sh").read_text(encoding="utf-8")).group(1)
    repo = _copy_repo(tmp_path / "repo")
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}

    result = subprocess.run(
        [*command.split(), "-c", "print('ran')"], cwd=repo, env=env,
        capture_output=True, text=True, timeout=300,
    )

    assert result.returncode == 0 and "ran" in result.stdout, result.stderr
    assert not (repo / ".venv").exists()
    assert not (repo / "uv.lock").exists()


# ────────────────────────── 빌드 입력 (TC-44~TC-47) ──────────────────────────

_UNTRACKED = (
    "raven/core/templates/개인 메모.md",
    "raven/scratch.py",
    "dashboard/public/memo.json",
    "dashboard/src/scratch.ts",
)


@pytest.mark.parametrize("relative", _UNTRACKED)
def test_build_stops_on_untracked_file(tmp_path: Path, relative: str) -> None:
    repo = _git_repo(_copy_repo(tmp_path / "repo"))
    (repo / relative).write_text("{}\n", encoding="utf-8")
    bin_dir, npm_log = _fake_npm(tmp_path)
    out = tmp_path / "out"

    result = _build(repo, out, bin_dir)

    output = result.stdout + result.stderr
    assert not npm_log.exists(), output
    assert result.returncode != 0, output
    assert relative in output
    assert not list(out.glob("*.whl")) + list(out.glob("*.tar.gz"))


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_BUILD") != "1", reason="RAVEN_TEST_BUILD=1일 때만")
def test_build_leaves_ignored_file_out(tmp_path: Path) -> None:
    repo = _git_repo(_copy_repo(tmp_path / "repo"))
    marker = "IGNORED-MARKER-" + "51c2"
    (repo / "raven" / "tmp").mkdir()
    (repo / "raven" / "tmp" / "scratch.py").write_text(f"X = '{marker}'\n", encoding="utf-8")
    out = tmp_path / "out"

    result = _build(repo, out)

    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    archives = sorted(out.iterdir())
    assert len(archives) == 2, archives
    for archive in archives:
        found = [n for n, data in _members(archive).items() if marker.encode() in data or n.endswith("tmp/scratch.py")]
        assert not found, f"{archive.name}: {found}"


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_BUILD") != "1", reason="RAVEN_TEST_BUILD=1일 때만")
def test_build_works_before_new_root_and_script_files_are_committed(tmp_path: Path) -> None:
    repo = _git_repo(_copy_repo(tmp_path / "repo"))
    _git(repo, "rm", "-q", "--cached", "LICENSE", "pyproject.toml", "scripts/build-package.sh",
         "scripts/build_notices.py", "scripts/check_package.py")
    out = tmp_path / "out"

    result = _build(repo, out)

    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    assert sorted(a.name.endswith(".whl") for a in out.iterdir()) == [False, True]


@pytest.mark.parametrize("layout", ["no-git", "parent-repo"])
def test_build_requires_repository_root(tmp_path: Path, layout: str) -> None:
    parent = tmp_path / "parent"
    parent.mkdir()
    repo = _copy_repo(parent / "repo")
    if layout == "parent-repo":
        _git(parent, "init", "-q")
        _git(parent, "add", "-A")
    bin_dir, npm_log = _fake_npm(tmp_path)

    result = _build(repo, tmp_path / "out", bin_dir)

    output = result.stdout + result.stderr
    assert not npm_log.exists(), output
    assert result.returncode != 0, output
    assert "git 저장소 루트" in output
