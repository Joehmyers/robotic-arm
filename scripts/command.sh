#!/usr/bin/env bash
#
# command.sh: move the follower arm's joints from the terminal.
#
# Usage:
#   scripts/command.sh                        print where the arm is
#   scripts/command.sh --list                 print each joint's limits
#   scripts/command.sh wrist_flex=20          move one joint, in degrees
#   scripts/command.sh gripper=0              shut the gripper (0 to 100)
#   scripts/command.sh --relative elbow_flex=5
#   scripts/command.sh --seconds 4 wrist_roll=90
#
# The five arm joints take degrees from the middle of their calibrated travel,
# so 0 is the midpoint. The gripper takes 0 (shut) to 100 (open). Run --list to
# see the limits, which come from calibration/$FOLLOWER_ID.json.
#
# This commands the follower only. The leader arm is an input device: you move
# it by hand and the follower copies it (scripts/teleoperate.sh).
#
# Set PYTHON to pick a different interpreter.
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require FOLLOWER_PORT FOLLOWER_ID

run "${PYTHON:-python}" "$repo_root/src/arm_command.py" \
  --port "$FOLLOWER_PORT" \
  --id "$FOLLOWER_ID" \
  --calibration-dir "$CALIBRATION_DIR" \
  "$@"
