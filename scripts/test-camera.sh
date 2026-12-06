#!/usr/bin/env bash
#
# test-camera.sh: save one frame from the arm camera, with the settings in
# config/machine.env, so you can see what a recording would contain.
#
# Usage: scripts/test-camera.sh [output.png]
#
# The frame goes to assets/camera/frame.png unless you name another file.
# On macOS, run it from Terminal.app: the Claude desktop app cannot ask for
# camera permission, so a run from there reports "not authorized".
#
# Set PYTHON to pick a different interpreter.
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require CAMERA_INDEX

run "${PYTHON:-python}" "$repo_root/src/camera_frame.py" \
  --index "$CAMERA_INDEX" \
  --width "${CAMERA_WIDTH:-640}" \
  --height "${CAMERA_HEIGHT:-480}" \
  --fps "${CAMERA_FPS:-30}" \
  --out "${1:-$repo_root/assets/camera/frame.png}"
