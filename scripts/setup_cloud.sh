#!/usr/bin/env bash
# Prepare a fresh Linux (cloud) machine for the bench: Blender 5.2 in a virtual screen, OCR, Python env, data.
# Safe to run again; each part is skipped when already there.
set -euo pipefail
BLENDER_VERSION="${BLENDER_VERSION:-5.2.5}"
BLENDER_DIR=/opt/blender
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

need_apt=()
for pair in xvfb-run:xvfb import:imagemagick tesseract:tesseract-ocr; do
  command -v "${pair%%:*}" >/dev/null || need_apt+=("${pair##*:}")
done
[ -f /usr/share/tesseract-ocr/5/tessdata/kor.traineddata ] || need_apt+=(tesseract-ocr-kor)
# Blender's runtime libraries that slim images may lack
for lib in libxi6 libxkbcommon0 libsm6 libgl1 libegl1 libxrender1 libxxf86vm1 libxfixes3; do
  dpkg -s "$lib" >/dev/null 2>&1 || need_apt+=("$lib")
done
if [ ${#need_apt[@]} -gt 0 ]; then
  apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -y -q "${need_apt[@]}"
fi

if [ ! -x "$BLENDER_DIR/current/blender" ] || ! "$BLENDER_DIR/current/blender" --version | grep -q "Blender $BLENDER_VERSION"; then
  mkdir -p "$BLENDER_DIR"
  name="blender-${BLENDER_VERSION}-linux-x64"
  curl -sSfL "https://download.blender.org/release/Blender${BLENDER_VERSION%.*}/${name}.tar.xz" | tar xJ -C "$BLENDER_DIR"
  ln -sfn "$BLENDER_DIR/$name" "$BLENDER_DIR/current"
fi

cd "$ROOT"
command -v uv >/dev/null || pip install -q uv
uv sync -q

# Data (manual chunks, vectors, UI names, dev scenes). Not in git; the project's shared folder keeps a copy.
if [ ! -d data/chunks ]; then
  for tgz in /mnt/project-files/v2/data/v2_data.tgz "${BT_DATA_TGZ:-}"; do
    if [ -n "$tgz" ] && [ -f "$tgz" ]; then mkdir -p data && tar xzf "$tgz" -C data && break; fi
  done
fi
# Menu screenshot readings (bench/run.py) cost API money on a fresh machine; the shared folder keeps a copy.
# Copy runs/menu_read_cache.json back there after a session that read new menus.
MENU_CACHE=/mnt/project-files/v2/data/menu_read_cache.json
if [ ! -f runs/menu_read_cache.json ] && [ -f "$MENU_CACHE" ]; then mkdir -p runs && cp "$MENU_CACHE" runs/; fi
[ -d data/chunks ] || echo "note: data/ missing (needs v2_data.tgz); bench runs that need scenes will fail" >&2
echo "ready: $("$BLENDER_DIR/current/blender" --version | head -1)"
