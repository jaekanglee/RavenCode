#!/usr/bin/env bash
# 데스크톱 릴리스 버전 정하기 — `make desktop-release`의 첫 단계.
#
# 현재 버전(tauri.conf.json)을 보여주고 몇 버전으로 올릴지 묻는다. 입력한 버전으로
# bump-desktop-version.sh를 돌린 뒤 버전 파일만 커밋하고, 태그를 만들어 원격에 올린다.
# 그래야 뒤따르는 preflight(태그가 원격에 있어야 함)와 빌드가 새 버전으로 돈다.
# 이 단계가 없을 때는 범프를 잊으면 같은 버전이 --clobber로 계속 다시 올라갔다.
#
#   - Enter만 누르면 패치 버전 +1 (0.3.0 → 0.3.1)
#   - 현재 버전을 그대로 입력하면 범프 없이 같은 버전을 다시 올린다 (업로드 실패 재시도용)
#   - VERSION=x.y.z 를 주면 묻지 않는다 (make desktop-release VERSION=0.4.0)
#   - 현재 버전 태그가 로컬에만 있으면 기본값을 현재 버전으로 두고 push를 재개한다.
# push 권한은 버전 파일을 바꾸기 전에 확인한다. push 실패 후 범프 커밋이 남아
# 다음 실행에서 버전만 다시 올라가는 일을 막는다.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC_TAURI="desktop/src-tauri"

CURRENT="$(python3 -c "import json;print(json.load(open('$REPO_ROOT/$SRC_TAURI/tauri.conf.json'))['version'])")"
IFS=. read -r MAJOR MINOR PATCH <<< "$CURRENT"
NEXT="$MAJOR.$MINOR.$((PATCH + 1))"

cd "$REPO_ROOT"
if ! git push --dry-run --quiet origin HEAD >/dev/null 2>&1; then
  echo "❌ origin 에 push 할 수 없어 아무것도 바꾸지 않고 멈춥니다."
  echo "   원격 저장소의 쓰기 권한과 gh 인증 계정을 확인하세요."
  exit 1
fi

UNPUSHED=""
if git rev-parse -q --verify "refs/tags/v$CURRENT" >/dev/null \
  && [ -z "$(git ls-remote --tags origin "refs/tags/v$CURRENT")" ]; then
  UNPUSHED=1
  echo "⚠️  태그 v$CURRENT 가 로컬에만 있습니다 — 지난 실행이 push 단계에서 멈춘 것 같습니다."
  echo "   현재 버전을 고르면(Enter) 범프 없이 push부터 이어갑니다."
  NEXT="$CURRENT"
fi

VERSION="${VERSION:-}"
if [ -z "$VERSION" ]; then
  # make가 stdin을 넘겨주지 않을 수 있어 터미널에서 직접 읽는다.
  if ! printf '현재 데스크톱 버전은 %s 입니다. 몇 버전으로 올릴까요? [%s]: ' "$CURRENT" "$NEXT" 2>/dev/null > /dev/tty; then
    echo "❌ 버전을 물어볼 터미널이 없습니다 — make desktop-release VERSION=x.y.z 로 지정하세요."
    exit 1
  fi
  read -r VERSION < /dev/tty || true
  VERSION="${VERSION:-$NEXT}"
fi
VERSION="${VERSION#v}"

if [ "$VERSION" = "$CURRENT" ]; then
  if [ -n "$UNPUSHED" ]; then
    git push origin HEAD "refs/tags/v$CURRENT"
    echo "✅ v$CURRENT 푸시 완료 — 범프 없이 빌드를 이어갑니다."
  else
    echo "↻ 범프 없이 $CURRENT 를 다시 릴리스합니다."
  fi
  exit 0
fi
if [ -n "$UNPUSHED" ]; then
  echo "⚠️  로컬 태그 v$CURRENT 는 유지하고 선택한 버전으로 진행합니다."
fi

# 형식·다운그레이드·태그 중복 검사는 범프 스크립트가 한다.
RAVEN_RELEASE_FLOW=1 bash "$REPO_ROOT/scripts/bump-desktop-version.sh" "$VERSION"

# 버전 파일만 커밋한다 — 다른 작업 중인 변경이 릴리스 커밋에 섞이지 않게.
git commit -m "chore(desktop): v$VERSION" -- \
  "$SRC_TAURI/tauri.conf.json" "$SRC_TAURI/Cargo.toml" "$SRC_TAURI/Cargo.lock"
git tag -a "v$VERSION" -m "Raven v$VERSION"
# --tags 대신 이 태그만 — 로컬에 남은 다른 태그가 딸려 올라가지 않게.
git push origin HEAD "refs/tags/v$VERSION"
echo "✅ v$VERSION 커밋·태그·푸시 완료 — 빌드를 이어갑니다."
