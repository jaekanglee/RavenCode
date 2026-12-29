#!/usr/bin/env bash
# PyPI 배포물(wheel + sdist) 빌드 → 검사. 업로드는 하지 않는다.
#
#   scripts/build-package.sh [출력 폴더, 기본 dist/]
#
# 필요: git, uv, npm. 중간물은 전부 레포 밖 임시 폴더에 만든다 — 레포의 dashboard/dist나
# public/api(= `raven export` 결과, vault 내용)는 읽지 않는다.
#
# raven/·dashboard/는 git이 추적하는 파일만(작업 폴더의 현재 내용) 담는다. 두 폴더에
# 추적되지도 무시되지도 않은 파일이 있으면 멈춘다 — 조용히 빼면 새 모듈이 빠진
# 패키지가 나온다. 루트 파일과 scripts/는 이름을 지정해 담는다.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ "$(git -C "$ROOT" rev-parse --is-inside-work-tree 2>/dev/null)" != "true" ] ||
  [ -n "$(git -C "$ROOT" rev-parse --show-cdup)" ]; then
  echo "❌ $ROOT 가 git 저장소 루트여야 합니다 — 추적 파일 목록으로 배포물을 만듭니다." >&2
  exit 1
fi
UNTRACKED="$(git -C "$ROOT" -c core.quotepath=false ls-files --others --exclude-standard -- raven dashboard)"
if [ -n "$UNTRACKED" ]; then
  echo "❌ 추적되지 않은 파일이 있어 멈춥니다. git add 하거나 지우거나 .gitignore에 넣으세요:" >&2
  echo "$UNTRACKED" >&2
  exit 1
fi

mkdir -p "${1:-$ROOT/dist}"
OUT="$(cd "${1:-$ROOT/dist}" && pwd)"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
PKG="$STAGE/pkg"
WEB="$STAGE/dashboard"
BUNDLED="$PKG/raven/_bundled"

# copy_tracked <폴더> <대상>: <폴더>의 추적 파일만 <대상> 아래에 같은 구조로 복사.
copy_tracked() {
  local path rel
  while IFS= read -r -d '' path; do
    rel="${path#"$1"/}"
    case "$1/$rel" in
      raven/_bundled/* | dashboard/public/api/*) continue ;;
    esac
    [ -e "$ROOT/$path" ] || continue # 작업 폴더에서 지운 파일
    mkdir -p "$2/$(dirname "$rel")"
    cp -P "$ROOT/$path" "$2/$rel"
  done < <(git -C "$ROOT" ls-files -z -- "$1")
}

echo "--- 패키지 소스 복사 ---"
mkdir -p "$PKG"
copy_tracked raven "$PKG/raven"
cp "$ROOT/pyproject.toml" "$ROOT/README.md" "$ROOT/LICENSE" "$ROOT/requirements.txt" "$PKG/"

echo "--- 대시보드 빌드 ---"
copy_tracked dashboard "$WEB"
(cd "$WEB" && npm ci --no-audit --no-fund --loglevel=error && npm run build --silent)
mkdir -p "$BUNDLED/dashboard" "$BUNDLED/scripts"
cp -R "$WEB/dist" "$BUNDLED/dashboard/dist"
python3 "$ROOT/scripts/build_notices.py" "$WEB" "$BUNDLED/THIRD_PARTY_NOTICES.txt"
for script in build_db.py export_static.py gate.py; do
  cp "$ROOT/scripts/$script" "$BUNDLED/scripts/"
done

echo "--- wheel·sdist 빌드 ---"
uv build --quiet --out-dir "$STAGE/out" "$PKG"

echo "--- 검사 ---"
python3 "$ROOT/scripts/check_package.py" "$STAGE"/out/*.whl "$STAGE"/out/*.tar.gz

# 검사를 통과한 것만 내놓는다.
mv "$STAGE"/out/*.whl "$STAGE"/out/*.tar.gz "$OUT/"
echo "--- 완료: $OUT ---"
