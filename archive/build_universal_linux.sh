#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

ENGINE=""
if command -v podman >/dev/null 2>&1; then
  ENGINE="podman"
elif command -v docker >/dev/null 2>&1; then
  ENGINE="docker"
else
  echo "Error: Neither podman nor docker is installed." >&2
  echo "Install one first (Arch/CachyOS: sudo pacman -S podman  |  Debian/Ubuntu: sudo apt install podman)" >&2
  exit 1
fi

IMAGE="quire-linux-universal:22.04"
OUT_DIR="$DIR/dist_universal"
WORK_TMP="$(mktemp -d "${TMPDIR:-/tmp}/quire-univ.XXXXXX")"
trap 'rm -rf "$WORK_TMP"' EXIT

mkdir -p "$OUT_DIR"
cp -a "$DIR/." "$WORK_TMP/"
rm -rf "$WORK_TMP/.venv" "$WORK_TMP/dist" "$WORK_TMP/build" "$WORK_TMP/dist_universal"

"$ENGINE" build -f "$DIR/Dockerfile.linux-universal" -t "$IMAGE" "$DIR"
"$ENGINE" run --rm \
  -v "$WORK_TMP:/src:Z" \
  -v "$OUT_DIR:/out:Z" \
  "$IMAGE"

echo "Universal glibc-2.35 bundles written to: $OUT_DIR"
ls -lh "$OUT_DIR"
