#!/usr/bin/env python3
"""대시보드 번들에 들어가는 npm 라이브러리의 라이선스 고지 파일을 만든다.

    python3 scripts/build_notices.py <dashboard 폴더 (npm ci 이후)> <출력 파일>

대상은 package-lock.json의 런타임(dev가 아닌) 패키지 전부다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_TEXT_PREFIXES = ("license", "licence", "copying", "notice")


def runtime_packages(lock: dict) -> list[tuple[str, dict]]:
    return sorted(
        (path, meta)
        for path, meta in lock["packages"].items()
        if path.startswith("node_modules/") and not meta.get("dev") and not meta.get("devOptional")
    )


def _author(manifest: dict) -> str:
    author = manifest.get("author")
    if isinstance(author, dict):
        return " ".join(str(author[k]) for k in ("name", "email") if author.get(k))
    return str(author or "")


def entry(dashboard: Path, path: str, meta: dict) -> str:
    name = path.rsplit("node_modules/", 1)[1]
    folder = dashboard / path
    manifest_file = folder / "package.json"
    manifest = json.loads(manifest_file.read_text(encoding="utf-8")) if manifest_file.is_file() else {}
    lines = ["=" * 78, f"{name} {meta.get('version', '')}".rstrip(),
             f"License: {meta.get('license') or manifest.get('license') or '(표기 없음)'}"]
    texts = sorted(
        p for p in (folder.iterdir() if folder.is_dir() else [])
        if p.is_file() and p.name.lower().startswith(_TEXT_PREFIXES)
    )
    if texts:
        for text in texts:
            lines += ["", f"--- {text.name} ---", text.read_text(encoding="utf-8", errors="replace").strip()]
    else:
        lines += ["", "(원 패키지에 라이선스 본문이 없습니다.)"]
        if _author(manifest):
            lines.append(f"Author: {_author(manifest)}")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    dashboard, output = Path(argv[0]), Path(argv[1])
    lock = json.loads((dashboard / "package-lock.json").read_text(encoding="utf-8"))
    packages = runtime_packages(lock)
    header = (
        "Third-party notices — Raven 대시보드 번들에 포함된 npm 라이브러리\n"
        f"패키지 수: {len(packages)}\n\n"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(header + "\n".join(entry(dashboard, p, m) for p, m in packages), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
