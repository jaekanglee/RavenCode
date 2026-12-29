#!/usr/bin/env bash
# Prepare bundled Python + Raven source for Tauri .app packaging.
# Usage: bash scripts/prepare-bundle.sh
#
# Creates desktop/src-tauri/resources/{python,raven}/ for Tauri bundle.resources.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RESOURCES="$REPO_ROOT/desktop/src-tauri/resources"
PYTHON_VERSION="3.13.14"
PBS_TAG="20260718"

# Detect architecture
ARCH="$(uname -m)"
case "$ARCH" in
  arm64)  PBS_TARGET="aarch64-apple-darwin" ;;
  x86_64) PBS_TARGET="x86_64-apple-darwin" ;;
  *)      echo "Unsupported arch: $ARCH" >&2; exit 1 ;;
esac

PBS_NAME="cpython-${PYTHON_VERSION}+${PBS_TAG}-${PBS_TARGET}-install_only.tar.gz"
PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_TAG}/${PBS_NAME}"

echo "=== Raven Desktop Bundle Preparation ==="
echo "Target: $PBS_TARGET (Python $PYTHON_VERSION)"
echo ""

# Clean previous resources
rm -rf "$RESOURCES"
mkdir -p "$RESOURCES"

# 1. Download python-build-standalone
echo "[1/4] Downloading python-build-standalone..."
TMPDIR_BUNDLE="$(mktemp -d)"
trap 'rm -rf "$TMPDIR_BUNDLE"' EXIT

if [ -f "$REPO_ROOT/.cache/${PBS_NAME}" ]; then
  echo "  Using cached: .cache/${PBS_NAME}"
  cp "$REPO_ROOT/.cache/${PBS_NAME}" "$TMPDIR_BUNDLE/"
else
  echo "  Downloading from GitHub..."
  mkdir -p "$REPO_ROOT/.cache"
  curl -L --progress-bar -o "$TMPDIR_BUNDLE/${PBS_NAME}" "$PBS_URL"
  cp "$TMPDIR_BUNDLE/${PBS_NAME}" "$REPO_ROOT/.cache/${PBS_NAME}"
fi

echo "[2/4] Extracting Python..."
tar -xzf "$TMPDIR_BUNDLE/${PBS_NAME}" -C "$TMPDIR_BUNDLE"
mv "$TMPDIR_BUNDLE/python" "$RESOURCES/python"

# Verify
"$RESOURCES/python/bin/python3" --version

# 3. Install dependencies
echo "[3/4] Installing dependencies into bundled Python..."
# Ignore user site-packages, PYTHON* variables and user pip configuration.
# Otherwise pip can report a dependency in ~/.local as already installed.
BUNDLED_PIP=("$RESOURCES/python/bin/python3" -I -m pip --isolated)

# Core runtime dependencies — requirements.txt가 단일 진실 원천이다.
# 여기에 핀을 다시 하드코딩하지 말 것: 번들만 `mcp>=1.28`(상한 없음)을 들고
# 있던 탓에 mcp 2.0.0이 딸려 들어와 mcp.server.fastmcp import가 깨졌다.
"${BUNDLED_PIP[@]}" install --quiet --no-cache-dir -r "$REPO_ROOT/requirements.txt"

# 설치 결과 검증 — requirements.txt의 패키지가 하나라도 빠지면 번들을 만들지 않는다.
# v0.3.1 배포본에 python-frontmatter가 빠져 그래프 API와 wiki.db 재빌드가 조용히 실패했다.
"$RESOURCES/python/bin/python3" -I - "$REPO_ROOT/requirements.txt" <<'PY'
import re, sys
from importlib.metadata import PackageNotFoundError, version

missing = []
for line in open(sys.argv[1], encoding="utf-8"):
    m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", line.split("#", 1)[0])
    if not m:
        continue
    try:
        version(m.group(1))
    except PackageNotFoundError:
        missing.append(m.group(1))
if missing:
    sys.exit("  ❌ 번들 Python에 설치되지 않은 패키지: " + ", ".join(missing))
print("  ✅ requirements.txt 패키지 모두 설치됨")
PY

echo "  Installed packages:"
"${BUNDLED_PIP[@]}" list --format=columns | wc -l | xargs echo "   "

# 3b. console script shebangs contain absolute build paths → find Python relative to the script.
echo "[3b] Rewriting bundled console script shebangs..."
"$RESOURCES/python/bin/python3" -I - "$RESOURCES/python/bin" <<'PY'
import pathlib
import sys

POLYGLOT = (
    b"#!/bin/sh\n"
    b"'''exec' \"$(dirname -- \"$0\")/python3\" \"$0\" \"$@\"\n"
    b"' '''\n"
)

for path in sorted(pathlib.Path(sys.argv[1]).iterdir()):
    if not path.is_file() or path.is_symlink():
        continue
    data = path.read_bytes()
    if not data.startswith(b"#!"):
        continue
    first, sep, body = data.partition(b"\n")
    if not sep or b"/python3" not in first:
        continue
    path.write_bytes(POLYGLOT + body)
PY

# 4. Copy Raven source
echo "[4/4] Copying Raven source..."
mkdir -p "$RESOURCES/raven"
cp -R "$REPO_ROOT/raven" "$RESOURCES/raven/raven"

# Raven Product Feedback Brief: raven/core/db.py's build_db()
# looks for scripts/build_db.py next to the raven/ package and falls back
# to _inline_build() when it's missing — a fallback that (until v0.7.185)
# never populated the `links` table at all, so any vault built through the
# packaged app had empty wiki_graph edges / backlinks. Bundle the canonical
# builder so the app never takes that fallback path.
mkdir -p "$RESOURCES/raven/scripts"
cp "$REPO_ROOT/scripts/build_db.py" "$RESOURCES/raven/scripts/build_db.py"

# Remove __pycache__ and test artifacts
find "$RESOURCES/raven" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find "$RESOURCES/raven" -name "*.pyc" -delete 2>/dev/null || true

# 5. Compile only after the final source copy and cache cleanup. Hash-based bytecode
# stays valid when make-dmg.sh copies the resources and can still be read with -B.
echo "[5] Compiling Python and Raven with unchecked-hash bytecode..."
"$RESOURCES/python/bin/python3" -I -m compileall -q -f --invalidation-mode unchecked-hash -s "$RESOURCES" "$RESOURCES/python/lib/python3.13" "$RESOURCES/raven"

echo ""
echo "=== Bundle ready ==="
echo "Resources: $RESOURCES"
du -sh "$RESOURCES/python" "$RESOURCES/raven" 2>/dev/null
echo ""
echo "Next: cd desktop && npm run desktop:build"
