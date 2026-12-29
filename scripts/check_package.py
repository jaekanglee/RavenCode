#!/usr/bin/env python3
"""배포물(wheel·sdist) 검사기 — 허용 목록 밖 파일이나 금지 패턴이 있으면 실패.

    python3 scripts/check_package.py dist/*.whl dist/*.tar.gz

예외는 값 전체가 정확히 같을 때만 통과한다: 예시 경로 `/Users/username`, npm 고지 파일 안의
저작자 이메일, 아래 `_ALLOWED_ADDRESSES`의 공개 상수.
exit: 0 통과 / 1 위반 / 2 사용법 오류
"""
from __future__ import annotations

import ipaddress
import re
import sys
import tarfile
import zipfile
from pathlib import Path

NOTICES = "raven/_bundled/THIRD_PARTY_NOTICES.txt"
_DIST = r"raven/_bundled/dashboard/dist/"

# 두 배포물에 공통으로 허용하는 파일
_COMMON = (
    r"raven/(?!_bundled/)([A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.py",
    # 템플릿 문서는 이름을 나열한다 — 폴더에 놓인 개인 메모가 딸려 가지 않게.
    r"raven/core/templates/(log|wikisys-policy|agent/SCHEMA|agent/TOOLS|policy/VAULT-POLICY"
    r"|system/OPERATIONS|system/WELCOME)\.md",
    r"raven/mcp/README\.md",
    r"raven/_bundled/scripts/(build_db|export_static|gate)\.py",
    re.escape(NOTICES),
    _DIST + r"(index\.html|boot-theme\.js|favicon\.svg|manifest\.webmanifest|sw\.js|workbox-[A-Za-z0-9_-]+\.js)",
    _DIST + r"assets/[A-Za-z0-9._-]+-[A-Za-z0-9_-]{8}\.(js|css)",  # Vite의 8자 해시
)
_WHEEL = _COMMON + (
    r"ravenwiki-[0-9A-Za-z.]+\.dist-info/(METADATA|WHEEL|RECORD|entry_points\.txt|top_level\.txt|licenses/LICENSE)",
)
_SDIST = _COMMON + (
    r"PKG-INFO|pyproject\.toml|README\.md|LICENSE|requirements\.txt|setup\.cfg",
    r"ravenwiki\.egg-info/(PKG-INFO|SOURCES\.txt|dependency_links\.txt|entry_points\.txt|requires\.txt|top_level\.txt)",
)

_SECRETS = re.compile(
    r"AIza[0-9A-Za-z_-]{35}"
    r"|AKIA[0-9A-Z]{16}"
    r"|gh[pousr]_[A-Za-z0-9]{36,}"
    r"|github_pat_[A-Za-z0-9_]{60,}"
    r"|(?<![A-Za-z0-9_-])sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}"
    r"|xox[abposr]-[0-9]+-[A-Za-z0-9-]{10,}"
    r"|pypi-AgEI[A-Za-z0-9_-]{30,}"
    r"|tskey-[a-z]+-[A-Za-z0-9-]{16,}"
    r"|(?<![A-Za-z0-9_-])rv[ngs]_[A-Za-z0-9_-]{32,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|GOCSPX-[A-Za-z0-9_-]{20,}"
    r"|(?<![A-Za-z0-9_-])xapp-[0-9]-[A-Za-z0-9-]{20,}"
    r"|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
)
# 구분자는 겹치거나(`//`) 이스케이프(`\/`)·URL 인코딩(`%2F`, `%5C`)돼도 구분자다.
_SEP = r"(?:\\+|/|%2[Ff]|%5[Cc])+"
# 사용자명은 다음 구분자·따옴표·줄 끝까지 전부다(공백·`@`·`+` 포함) — 앞부분만 보고
# 예외로 넘기지 않는다. 첫 글자는 문자·숫자 등이어야 한다(`/Users/<name>`, `/Users/…` 제외).
_USERNAME = (
    r"(?:[\w.-]|%(?!2[Ff]|5[Cc])[0-9A-Fa-f]{2})"
    r"""(?:[^/\\"'`\r\n%]|%(?!2[Ff]|5[Cc]))*"""
)
_HOME = re.compile(rf"(?P<prefix>{_SEP}(?:Users|home){_SEP})(?P<user>{_USERNAME})")
_IPV4 = re.compile(r"(?<!\d)(?<!\d\.)(?:\d{1,3}\.){3}\d{1,3}(?!\d)(?!\.\d)(?:/\d{1,2})?")
_IPV6_TAILSCALE = re.compile(r"(?<![0-9A-Fa-f:])fd7a:115c:a1e0:[0-9A-Fa-f:]*(?:/\d{1,3})?", re.IGNORECASE)
_TS_HOST = re.compile(r"(?:[A-Za-z0-9_-]+\.)+ts\.net(?![A-Za-z0-9-])", re.IGNORECASE)
_PRIVATE_NETWORKS = tuple(
    ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")
)
_ALLOWED_ADDRESSES = frozenset({
    "100.64.0.0/10",  # 대역 표기
    "fd7a:115c:a1e0::/48",  # 대역 표기
    "100.100.100.100",  # Tailscale 서비스 주소
    "192.168.0.15",  # 대시보드 입력 예시
})
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def read_members(archive: Path) -> list[tuple[str, str, bytes]]:
    """(배포물 안 전체 이름, 허용 목록과 비교할 이름, 내용)."""
    if archive.name.endswith(".whl"):
        with zipfile.ZipFile(archive) as z:
            return [(n, n, z.read(n)) for n in z.namelist() if not n.endswith("/")]
    out = []
    with tarfile.open(archive) as t:
        for member in t.getmembers():
            if member.isdir():
                continue
            # sdist는 `ravenwiki-<버전>/` 아래에 담긴다.
            top, _, rel = member.name.partition("/")
            if not re.fullmatch(r"ravenwiki-[0-9A-Za-z.]+", top):
                rel = member.name
            data = t.extractfile(member).read() if member.isfile() else b""
            out.append((member.name, rel if member.isfile() else "", data))
    return out


def _private_addresses(text: str) -> list[str]:
    found = []
    for match in _IPV4.finditer(text):
        try:
            address = ipaddress.ip_address(match.group().split("/")[0])
        except ValueError:  # 999.1.1.1 처럼 주소가 아닌 숫자열
            continue
        if any(address in network for network in _PRIVATE_NETWORKS):
            found.append(match.group())
    found += [m.group() for m in _IPV6_TAILSCALE.finditer(text)]
    return [value for value in found if value not in _ALLOWED_ADDRESSES]


def _findings(rel: str, text: str) -> list[tuple[str, str]]:
    """(규칙 이름, 출력해도 되는 앞부분). 값 전체와 사용자명은 돌려주지 않는다."""
    found = [("비밀값", m.group()[:4]) for m in _SECRETS.finditer(text)]
    for match in _HOME.finditer(text):
        if match["prefix"] == "/Users/" and match["user"] == "username":
            continue
        found.append(("홈 경로", match["prefix"]))
    found += [("사설·Tailscale IP", value[:4]) for value in _private_addresses(text)]
    found += [("Tailscale 호스트", m.group()[:4]) for m in _TS_HOST.finditer(text)]
    if rel != NOTICES:
        found += [("이메일", m.group()[:4]) for m in _EMAIL.finditer(text)]
    return sorted(set(found))


def violations(archive: Path) -> list[str]:
    allowed = [re.compile(p) for p in (_WHEEL if archive.name.endswith(".whl") else _SDIST)]
    found = []
    for name, rel, data in read_members(archive):
        if not any(p.fullmatch(rel) for p in allowed):
            found.append(f"{name}: 허용 목록 밖 파일")
        text = data.decode("utf-8", errors="replace")
        # 값은 앞 몇 글자만 남긴다 — 검사 로그가 다시 유출 경로가 되지 않게.
        found += [f"{name}: {label} ({head}…)" for label, head in _findings(rel, text)]
    return found


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: check_package.py <wheel|sdist> ...", file=sys.stderr)
        return 2
    failed = False
    for arg in argv:
        problems = violations(Path(arg))
        for problem in problems:
            print(f"❌ {Path(arg).name}: {problem}")
        if problems:
            failed = True
        else:
            print(f"✅ {Path(arg).name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
