# robotic-arm

Runs a pair of SO-101 robot arms with [LeRobot](https://huggingface.co/docs/lerobot/so101),
the Hugging Face robot library. One arm, the **leader**, you move by hand. The
other, the **follower**, copies it. You can record those moves as a dataset
(a saved set of episodes) to train a model later.

Built from a template repo; `AGENTS.md` holds the rules for coding agents.

## Versions used

Run `scripts/versions.sh` and replace these lines with its output.

- Python: <!-- fill in, e.g. 3.10 -->
- LeRobot: <!-- fill in, e.g. 0.4.x; "editable" if installed from a git clone -->

## Install

1. Install LeRobot and its motor driver. The SO-101 motors are Feetech motors,
   and LeRobot loads their driver only when you ask for it. From a clone of
   LeRobot:

   ```bash
   pip install -e ".[feetech]"
   ```

   Or, from PyPI (the Python package index), if that is how you installed:

   ```bash
   pip install "lerobot[feetech]"
   ```

2. Copy the machine config and edit the copy:

   ```bash
   cp config/machine.env.example config/machine.env
   ```

3. Log in to Hugging Face once, so datasets can upload. The token stays in your
   home folder, never in this repo:

   ```bash
   huggingface-cli login
   ```

## Machine config

`config/machine.env` holds what differs between computers: the USB port of each
arm, the camera number, and the arm names. The scripts read it, so they stay the
same everywhere. Git ignores it; `config/machine.env.example` is the committed
template.

To find a port: `scripts/find-port.sh`. To find a camera number:
`lerobot-find-cameras opencv`.

## Run

| Step | Command |
|------|---------|
| Find an arm's USB port | `scripts/find-port.sh` |
| Set motor IDs (before assembly) | `scripts/setup-motors.sh follower` and `... leader` |
| Calibrate | `scripts/calibrate.sh follower` and `... leader` |
| Move the follower with the leader | `scripts/teleoperate.sh` |
| Record a dataset | `scripts/record.sh` |
| Move one joint by hand | `scripts/command.sh wrist_flex=20` |

Put `DRY_RUN=1` before any script to print the LeRobot command without running
it.

First time, in order: set up motors, calibrate both arms, teleoperate to
check, then record.

## Command one joint

`scripts/command.sh` moves the follower arm's joints without a leader arm in
your hand. Use it to check a joint turns the way you expect, to park the arm,
or to reproduce a pose.

```bash
scripts/command.sh                        # where the arm is now
scripts/command.sh --list                 # every joint and its limits
scripts/command.sh wrist_flex=20          # one joint, in degrees
scripts/command.sh gripper=0              # shut the gripper
scripts/command.sh --relative elbow_flex=5    # 5 degrees from here
scripts/command.sh --seconds 4 wrist_roll=90  # take 4 seconds over it

# Several joints at once. They travel together, not one after another.
scripts/command.sh --seconds 4 \
  shoulder_pan=25 shoulder_lift=-60 elbow_flex=50 wrist_flex=60 gripper=70
```

The five arm joints take **degrees from the middle of their calibrated
travel**, so 0 is the midpoint and the limits are symmetric. The gripper takes
0 (shut) to 100 (open). These are LeRobot's own units, the same ones
`teleoperate.sh` and `record.sh` work in. Run `--list` to see the limits for
your arm; they come from `calibration/$FOLLOWER_ID.json`.

Three things the script does for you:

- **Refuses a value outside the calibrated range.** LeRobot does not clamp
  degree targets, so `wrist_flex=500` would otherwise drive the joint into its
  hard stop.
- **Walks to the target in small steps** instead of jumping. Writing a goal
  position turns the motor's torque on, and a goal far from where the arm
  stands makes it snap there.
- **Stops if a joint falls behind its goal**, which means something is
  blocking it. Pressing on would trip the motor's overload protection, and
  clearing that needs a power cycle. Raise the allowance with `--tolerance`
  when the arm is carrying a load.

After a move the arm holds its pose. Pass `--release` to let the motors go
limp instead, which drops the arm under its own weight.

One rule covers the whole script: **it holds unless you pass `--release`.**
That includes a bare `scripts/command.sh` with no joint, which still ends with
the motors on. Freeing an arm that was already loose costs nothing, but
freeing one that an earlier move raised drops it, and the script cannot tell
the two apart.

Why it cannot tell: LeRobot's `Robot.connect` runs `configure`, whose body
sits inside a `torque_disabled` block, and that block calls `enable_torque`
when it exits whatever the state was before. So every connect energises the
motors on the goal position left in their registers by whatever ran last,
which can move the arm before this script sends anything. The script frees
them again before it reads, so the reading is the arm's real pose, and sets
the goal to that pose before switching them back on.

It commands the follower only. The leader arm is an input device: you move it
by hand and the follower copies it.

## Calibration

Calibration files are in `calibration/`, one per arm: `follower_1.json` and
`leader_1.json`. They work only for the arms they were made on. See
[calibration/README.md](calibration/README.md) for which physical arm each
belongs to, and what to do after a rebuild or swap.

## Motor setup record

Which motor got which ID is in [docs/hardware.md](docs/hardware.md).

## What is not in git

Git ignores your Hugging Face token, recorded datasets and trained models (see
`.gitignore`). Datasets and models are large, so keep them on Hugging Face.

## Check the repo

```bash
ops/check.sh
```

This tests that each script builds the right command. It does not need a robot.
It has not been run against real arms.
