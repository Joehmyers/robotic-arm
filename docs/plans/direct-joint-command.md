# Plan: Command the follower arm's joints from the terminal

> **Status:** In Progress (steps 1 to 8 done; not yet committed)

## Overview

The repo can calibrate an arm, teleoperate it from a leader arm, and record a
dataset. It cannot move one joint on demand. Every motion path today needs a
second arm in your hand, so there is no way to check a joint's direction, park
the arm for storage, or reproduce a pose while debugging.

Add `scripts/command.sh`, which reads the present joint positions, works out a
target from `joint=value` arguments, and walks the arm there in small steps.
The pure logic (parse, validate, interpolate) lives in `src/arm_command.py` so
tests can exercise it against the committed calibration file with no arm
attached. The script commands the follower only: the leader is an input device
with no position control of its own.

## Units

LeRobot's `SOFollowerConfig.use_degrees` defaults to `True`, so this plan keeps
LeRobot's own units rather than inventing new ones:

- `shoulder_pan`, `shoulder_lift`, `elbow_flex`, `wrist_flex`, `wrist_roll`:
  degrees, measured from the midpoint of that joint's calibrated range, so 0 is
  the middle of its travel.
- `gripper`: 0 to 100, where 0 is shut and 100 is open.

## Three hazards this must handle

Each one is a real failure mode, found in LeRobot's own code or issue tracker.

1. **Out-of-range writes reach the motor.** In `lerobot/motors/motors_bus.py`,
   `_unnormalize` clamps the `range_0_100` and `range_m100_100` branches but
   **not** the `degrees` branch, so `wrist_flex=500` writes a raw tick far
   outside the calibrated range (LeRobot issue 3585). The script therefore
   checks every target against the range in `calibration/<id>.json` and refuses
   out-of-range values before it connects.
2. **The arm lurches when torque comes on.** `send_action` writes
   `Goal_Position`, and that write enables torque by itself. A first goal that
   differs from where the arm stands makes it snap there. The script reads the
   present position first, starts the target from it, and overrides only the
   joints you name.
3. **A blocking prompt.** `Robot._keep_calibration_file` calls `input()`, so
   `connect()` with its default `calibrate=True` stops and waits for ENTER. The
   script calls `connect(calibrate=False)` and fails with a clear message when
   the calibration file is missing.
4. **Every connect switches the motors on.** Found after the first version
   shipped, by reading `SerialMotorsBus.torque_disabled`: it calls
   `enable_torque` on exit whatever the state was going in, and `configure`
   wraps its whole body in it. So `connect` always leaves the motors holding
   the goal position left in their registers by whatever ran last, which can
   move the arm before this script sends anything. `settle` frees them before
   reading, and `engage` sets the goal to the present pose before switching
   them on, which is the fix in PickNik's pull request 4918.

## Steps

- [x] 1. Write `tests/test_arm_command.py` first (the file does not exist yet),
       asserting against `calibration/follower_1.json`: joint limits computed
       from `range_min`/`range_max`, an out-of-range target rejected, an unknown
       joint name rejected, `--relative` added to the present position, and an
       interpolation that starts at the present position and ends on target.
- [x] 2. Write `src/arm_command.py`: `joint_limits`, `parse_assignments`,
       `resolve_targets`, `plan_steps` as pure functions, plus a `main` that
       connects, reads, steps, and reports. `--seconds` sets the move duration
       (default 2), `--hz` the step rate (default 30), `--relative` treats
       values as offsets, `--list` prints each joint's limits and exits.
- [x] 3. Write `scripts/command.sh`, matching the other scripts: source
       `lib.sh`, `require FOLLOWER_PORT FOLLOWER_ID`, honour `DRY_RUN`.
- [x] 4. Hold position on exit. `SOFollowerConfig.disable_torque_on_disconnect`
       defaults to `True`, which drops the arm when the script ends. Pass
       `False` so the pose holds, and add `--release` for the old behaviour.
- [x] 5. Add a dry-run case to `tests/test_scripts.sh` for the new script.
- [x] 6. Point `CHECK_LINT` at `ruff check` and extend `CHECK_TEST` to run
       pytest alongside the shell tests, so the Python is checked too.
- [x] 7. Run `ops/check.sh`; fix any failures.
- [x] 8. Document the script in `README.md` and `AGENTS.md`.
- [x] 9. Add `settle` and `engage` for hazard 4, with tests asserting the call
       order (found when the first reading of the real arm left the motors on).
- [x] 10. Make a read hold the pose too, with `--release` to free the arm, so
       reading never drops an arm an earlier move raised.
- [ ] 11. Commit: `add a script to command the follower arm's joints`

## Files changed

| File | Change |
|------|--------|
| `src/arm_command.py` | New: parse, validate, interpolate, and send joint targets |
| `scripts/command.sh` | New: shell wrapper reading `config/machine.env` |
| `tests/test_arm_command.py` | New: covers the pure logic against the real calibration file, and the torque call order |
| `tests/test_scripts.sh` | Dry-run case for `command.sh` |
| `ops/check.sh` | `CHECK_LINT` set to ruff; `CHECK_TEST` also runs pytest |
| `README.md` | How to move a joint, and the units |
| `AGENTS.md` | Commands list entry |

## Verification

```bash
ops/check.sh

# The hazards, with no arm attached:
scripts/command.sh --list                 # prints each joint's limits
scripts/command.sh wrist_flex=500         # refuses: outside the calibrated range
scripts/command.sh elbow=10               # refuses: unknown joint
DRY_RUN=1 scripts/command.sh wrist_flex=20

# With the follower plugged in (all four confirmed on follower_1):
scripts/command.sh                        # prints present position, moves nothing
scripts/command.sh --relative shoulder_lift=25 elbow_flex=-25
scripts/command.sh --seconds 1.5 gripper=95
scripts/command.sh --seconds 4 \
  shoulder_pan=25 shoulder_lift=-60 elbow_flex=50 wrist_flex=60 wrist_roll=30 gripper=70
```

---

_Related spec: none (one script and its tests)_
