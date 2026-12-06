# Plan: Add the wrist camera to teleoperation and recording

> **Status:** In Progress (steps 1 to 8 and 12 done; steps 9 to 11 wait for a USB hub so the leader can connect)

## Overview

`scripts/lib.sh` already turns `CAMERA_INDEX` into LeRobot's `--robot.cameras`
option, and `teleoperate.sh` and `record.sh` already pass it. What is missing
is everything around it: the camera has never been detected on this Mac, its
number is not in `config/machine.env`, and nothing checks that the image is
usable before a recording run.

So most of this plan is hardware work with a check after each step. The code
change is small: one script, `scripts/test-camera.sh`, that grabs a single
frame with the settings in `machine.env`, so you can see what a dataset would
contain before you record it.

## State when this plan was written (2026-12-06)

- The camera is an ordinary USB camera. It is not on the motor chain: it has
  its own USB cable to the Mac.
- The Mac listed only its built-in FaceTime camera and no serial ports, so
  neither arm nor the camera was plugged in at that moment.
- `config/machine.env` has `CAMERA_INDEX=` empty, so scripts run without a camera.
- `LEADER_PORT` was set during the leader work (see `calibration/leader_1.json`,
  untracked). Teleoperation has not been run yet.
- `HF_USER` is still the placeholder `your-hugging-face-name`, which
  `record.sh` needs.
- A Mac usually has two USB-C ports. Two arms plus the camera is three
  devices, so a hub is needed for the full run.

## Steps

- [x] 1. **Plug in and detect.** Connect the camera (through the adapter or
       hub). Run `system_profiler SPCameraDataType`; it must list a second
       camera besides "FaceTime HD Camera". If not, change cable or port
       before going on.
- [x] 2. **Find its number.** Run `lerobot-find-cameras opencv`. Allow camera
       access if macOS asks. The output lists each camera with its index and
       saves one image per camera. The built-in camera is usually index 0,
       and an iPhone on the same Apple ID can appear as an extra camera, so
       match the entry by its saved image, not by guessing.
- [x] 3. **Check the image.** Open the saved image for the arm camera. It must
       be sharp, the right way up, and show the gripper tips. Note the
       resolution and frame rate it reports.
- [x] 4. **Write the settings.** Edit `config/machine.env` (gitignored): set
       `CAMERA_INDEX`, and `CAMERA_WIDTH`, `CAMERA_HEIGHT` and `CAMERA_FPS` to
       values the camera reported in step 3. Keep `CAMERA_NAME=front` unless
       you want a different key in the dataset.
- [x] 5. **Write the test first, then the script.** Add to
       `tests/test_scripts.sh` an `expect "test-camera.sh"` line for the
       fixture config (index 2, 640x480), then create `scripts/test-camera.sh`.
       It sources `lib.sh`, calls `require CAMERA_INDEX`, and runs
       `lerobot-find-cameras opencv --camera-index-or-path "$CAMERA_INDEX"`
       with the width, height and fps from the config, saving the frame under
       `assets/camera/`. If that flag set differs in LeRobot 0.7.0, read
       `lerobot-find-cameras --help` and use what it shows.
- [x] 6. **Run the new script** against the real camera. Confirm the saved
       frame matches step 3 at the configured size.
- [x] 7. **Mount the camera.** Park the follower compact and release the motors
       first (`scripts/command.sh --release`), so the arm cannot move while your
       hands are near it. Fix the camera on the wrist or gripper mount. Route
       the cable with slack for the full wrist roll and tie it along the arm.
       Run `scripts/test-camera.sh` again: the frame should now show the
       gripper tips and the workspace.
- [x] 8. **Check the cable against the joints.** With the camera mounted, move
       the wrist through its range with `scripts/command.sh --seconds 4
       wrist_roll=-90`, then `wrist_roll=90`, then back to 0. Watch the cable
       the whole way. Stop and re-route if it pulls tight. Park and release
       when done.
- [ ] 9. **Teleoperate with the camera.** Needs the leader on a second port.
       Run `scripts/teleoperate.sh`. The viewer window (`--display_data=true`)
       must show the camera image next to the joint values, and the
       follower must still track the leader. Look for dropped frames or a
       slower control loop than before.
- [ ] 10. **Dry-run the recording.** Set `HF_USER` in `machine.env` to your
        Hugging Face name and run `huggingface-cli login` once. Then
        `DRY_RUN=1 scripts/record.sh` and read the printed command: it must
        include the `--robot.cameras=` option with your values.
- [ ] 11. **Record one short episode** (`NUM_EPISODES=1`) and play it back in
        the viewer to confirm the video is in the dataset. This uploads to
        Hugging Face, so say so before doing it, and delete the test dataset
        afterwards if you do not want it.
- [x] 12. **Document it.** In `README.md`, add a "Camera" section under
        "Machine config": the commands from steps 2 and 5, the macOS
        permission prompt, and the Continuity Camera trap. In
        `docs/hardware.md`, record the camera model, its mount position and
        the cable route.
- [ ] 13. Run `ops/check.sh`; fix any failures.
- [ ] 14. Commit: `add a script to test the wrist camera`. Commit
        `calibration/leader_1.json` separately (`add calibration for the
        leader arm`), since it belongs to the leader work, not this change.

## Files changed

| File | Change |
|------|--------|
| `scripts/test-camera.sh` | new: capture one frame using the `machine.env` camera settings |
| `tests/test_scripts.sh` | add a dry-run check for `test-camera.sh` |
| `config/machine.env` | set `CAMERA_INDEX`, size and fps (gitignored, not committed) |
| `README.md` | new "Camera" section, run-table row |
| `docs/hardware.md` | camera model, mount and cable route |

## Risks

- **Wrong camera index.** The built-in or an iPhone camera can take the
  number you expect. Step 3 guards against it by checking the image.
- **Cable snags a joint.** Step 8 checks every wrist angle at slow speed.
- **Frame rate.** A USB camera that cannot hold the configured fps slows the
  teleoperation loop. Step 9 checks; lower `CAMERA_FPS` or the size if so.
- **USB ports.** Three devices need a hub on a two-port Mac.

## Verification

```bash
ops/check.sh
scripts/test-camera.sh          # saves one frame; open it and look
scripts/teleoperate.sh          # camera image visible in the viewer
DRY_RUN=1 scripts/record.sh     # command includes --robot.cameras=
```

---

_No spec: the change is one script and a config value, so the request itself
is the spec._
