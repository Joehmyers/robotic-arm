#!/usr/bin/env python
"""Move the follower arm's joints from the terminal.

Run it through `scripts/command.sh`, which reads `config/machine.env`.

Units follow LeRobot, whose `use_degrees` option defaults to true:

  shoulder_pan, shoulder_lift, elbow_flex, wrist_flex, wrist_roll
      degrees from the middle of that joint's calibrated travel, so 0 is
      the midpoint and the limits are symmetric.
  gripper
      0 to 100, where 0 is shut and 100 is open.

`--list` prints each joint's limits, taken from `calibration/<id>.json`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

# Encoder steps per turn of a Feetech STS3215, the motor in every SO-101 joint.
# LeRobot divides by resolution - 1, so the conversion below matches
# `_normalize` in lerobot/motors/motors_bus.py exactly.
RESOLUTION = 4096
MAX_RES = RESOLUTION - 1

BODY_JOINTS = (
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
)
GRIPPER = "gripper"
JOINTS = (*BODY_JOINTS, GRIPPER)

# The gripper is the one joint LeRobot normalises to a percentage.
GRIPPER_LIMITS = (0.0, 100.0)


class CommandError(ValueError):
    """A problem the person running the script can fix: a bad name or value."""


def load_calibration(path: Path) -> dict[str, dict]:
    """Read a LeRobot calibration file and check it covers every joint."""
    path = Path(path)
    if not path.is_file():
        raise CommandError(
            f"no calibration file at {path}\n"
            "       run scripts/calibrate.sh follower first"
        )
    try:
        calibration = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        raise CommandError(f"{path} is not valid JSON: {error}") from error

    missing = [joint for joint in JOINTS if joint not in calibration]
    if missing:
        raise CommandError(f"{path} lacks these joints: {', '.join(missing)}")
    for joint in JOINTS:
        entry = calibration[joint]
        for key in ("range_min", "range_max"):
            if key not in entry:
                raise CommandError(f"{path}: joint '{joint}' lacks {key}")
        if entry["range_min"] == entry["range_max"]:
            raise CommandError(
                f"{path}: joint '{joint}' has an empty range "
                f"({entry['range_min']}); recalibrate it"
            )
    return calibration


def _degrees(tick: float, range_min: int, range_max: int) -> float:
    """Convert a raw encoder tick to degrees, the way LeRobot does."""
    mid = (range_min + range_max) / 2
    return (tick - mid) * 360 / MAX_RES


def joint_limits(calibration: dict[str, dict]) -> dict[str, tuple[float, float]]:
    """The lowest and highest value each joint accepts, in its own units."""
    limits: dict[str, tuple[float, float]] = {}
    for joint in BODY_JOINTS:
        entry = calibration[joint]
        low = _degrees(entry["range_min"], entry["range_min"], entry["range_max"])
        high = _degrees(entry["range_max"], entry["range_min"], entry["range_max"])
        limits[joint] = (low, high)
    limits[GRIPPER] = GRIPPER_LIMITS
    return limits


def parse_assignments(tokens: list[str]) -> dict[str, float]:
    """Turn `["wrist_flex=20"]` into `{"wrist_flex": 20.0}`."""
    assignments: dict[str, float] = {}
    for token in tokens:
        name, separator, raw = token.partition("=")
        if not separator or not name or not raw:
            raise CommandError(
                f"cannot read '{token}'; write it as joint=value, "
                "for example wrist_flex=20"
            )
        if name in assignments:
            raise CommandError(f"joint '{name}' given twice")
        try:
            assignments[name] = float(raw)
        except ValueError as error:
            raise CommandError(f"'{raw}' is not a number (in '{token}')") from error
    return assignments


def resolve_targets(
    present: dict[str, float],
    assignments: dict[str, float],
    limits: dict[str, tuple[float, float]],
    relative: bool = False,
) -> dict[str, float]:
    """Work out where every joint should end up, and refuse what will not fit.

    The joints you do not name stay where they are. The range check matters:
    the degrees branch of LeRobot's `_unnormalize` does not clamp, so without
    it a mistyped value reaches the motor and drives the joint into its stop.
    """
    unknown = [name for name in assignments if name not in limits]
    if unknown:
        raise CommandError(
            f"unknown joint(s): {', '.join(unknown)}\n"
            f"       this arm has: {', '.join(JOINTS)}"
        )

    target = dict(present)
    for name, value in assignments.items():
        wanted = present[name] + value if relative else value
        low, high = limits[name]
        if not low <= wanted <= high:
            detail = f" ({present[name]:.1f} {value:+.1f})" if relative else ""
            raise CommandError(
                f"{name}={wanted:.1f}{detail} is outside its range "
                f"{low:.1f} to {high:.1f}"
            )
        target[name] = wanted
    return target


def step_count(seconds: float, hz: int) -> int:
    """How many goals to send for a move of this length. Never fewer than one."""
    return max(1, round(seconds * hz))


def plan_steps(
    present: dict[str, float], target: dict[str, float], steps: int
) -> list[dict[str, float]]:
    """Split the move into `steps` goals, from just after `present` to `target`.

    The first goal is one step away from where the arm stands, not the whole
    way. Writing `Goal_Position` turns the motor's torque on, so a first goal
    far from the present position makes the arm snap towards it.
    """
    if steps < 1:
        raise CommandError(f"a move needs at least one step, not {steps}")
    plan = []
    for index in range(1, steps):
        fraction = index / steps
        plan.append(
            {
                joint: present[joint] + (target[joint] - present[joint]) * fraction
                for joint in target
            }
        )
    plan.append(dict(target))  # exactly on target, with no rounding drift
    return plan


def read_present(robot) -> dict[str, float]:
    """The arm's joint positions now, without the camera frames."""
    observation = robot.get_observation()
    return {
        key.removesuffix(".pos"): float(value)
        for key, value in observation.items()
        if key.endswith(".pos")
    }


def configure_settings(robot) -> dict[tuple[str, str], int]:
    """The register values LeRobot's `configure` writes, keyed by (register, motor).

    Copied from `SOFollower.configure` and `MotorsBus.configure_motors` in
    LeRobot 0.7.0. If a later LeRobot changes them, `needs_configure` sees a
    difference and configures every run, which is the old, safe behaviour.
    """
    config = robot.config
    settings = {}
    for motor in robot.bus.motors:
        settings[("Return_Delay_Time", motor)] = 0
        for name in ("Maximum_Acceleration", "Acceleration"):
            if robot.bus._has_register(motor, name):
                settings[(name, motor)] = 254
        position_mode = robot.bus._definition(motor).operating_modes["position"]
        settings[("Operating_Mode", motor)] = position_mode
        settings[("P_Coefficient", motor)] = config.position_p_coefficient
        settings[("I_Coefficient", motor)] = config.position_i_coefficient
        settings[("D_Coefficient", motor)] = config.position_d_coefficient
        if motor == GRIPPER:
            settings[("Max_Torque_Limit", motor)] = 500
            settings[("Protection_Current", motor)] = 250
            settings[("Overload_Torque", motor)] = 25
    return settings


def needs_configure(robot) -> bool:
    """True if any motor lacks a setting `configure` would write.

    The settings stay in the motors between runs, so after the first connect
    since power-on they are usually all in place already.
    """
    for (name, motor), value in configure_settings(robot).items():
        if robot.bus.read(name, motor, normalize=False) != value:
            return True
    for motor, info in robot.bus.motors.items():
        # configure_motors clears Phase bit 4 on the STS3215.
        if info.model == "sts3215":
            if robot.bus.read("Phase", motor, normalize=False) & 0x10:
                return True
    return False


def connect(robot) -> bool:
    """Open the port, configuring the motors only if they need it.

    `Robot.connect` always runs `configure`, inside LeRobot's
    `torque_disabled` block: the motors go limp for some 50 register writes,
    and a raised arm sags under its own weight before they come back on.
    Skipping `configure` when every setting is already in place means
    connecting never touches the torque. Returns True if it configured.
    """
    robot.bus.connect()
    if needs_configure(robot):
        robot.configure()
        return True
    return False


def motors_holding(robot) -> bool:
    """True if every motor has its torque on, so the arm stands at its goal."""
    states = robot.bus.sync_read("Torque_Enable", normalize=False)
    return all(state == 1 for state in states.values())


def settle(robot, holding: bool = False) -> dict[str, float]:
    """Read where the arm really is, freeing the motors first unless `holding`.

    When `configure` runs, it leaves the motors switched on, holding whatever
    goal the last run left in their registers, which may not be where the arm
    stands. Freeing them first means the reading is the arm's real pose.

    When the motors were already on before this run connected (`holding`),
    nothing new was energised: the arm stands at its goal. Freeing it then
    would only drop a raised arm, so read without touching the torque.
    """
    if not holding:
        robot.bus.disable_torque()
    return read_present(robot)


def engage(robot, present: dict[str, float]) -> None:
    """Set the goal to where the arm stands, then switch the motors on.

    In this order the arm holds still as the torque arrives. The other order
    lets it chase a goal left over from an earlier run.
    """
    robot.send_action({f"{joint}.pos": value for joint, value in present.items()})
    robot.bus.enable_torque()


def start_pose(robot, present: dict[str, float], holding: bool) -> dict[str, float]:
    """The pose a move starts from, with the motors on and holding it.

    An arm that was already holding stays as it is, and the move starts from
    its goal. Under load a joint holds a few degrees short of its goal, so
    starting from the reading instead, and writing it back as the goal, would
    lower a raised arm by that much on every run. An arm that was not holding
    is engaged where it stands.
    """
    if holding:
        goal = robot.bus.sync_read("Goal_Position")
        return {joint: float(goal[joint]) for joint in present}
    engage(robot, present)
    return dict(present)


def finish_read(
    robot, present: dict[str, float], release: bool, holding: bool = False
) -> str:
    """Leave the motors holding or free after a read, and say which.

    Holding is the default because the two mistakes are not equal. Freeing an
    arm that was already loose costs nothing; freeing one that a previous move
    raised drops it under its own weight. A read never changes the goal of an
    arm that was already holding (see `start_pose`); a loose arm is engaged
    where it stands. `--release` leaves the motors off instead.
    """
    if release:
        return "motors off, so you can move it by hand"
    if not holding:
        engage(robot, present)
    return "holding this pose; pass --release to free it"


def describe(
    positions: dict[str, float], limits: dict[str, tuple[float, float]]
) -> str:
    """One line per joint: where it is and how far it can go."""
    lines = []
    for joint in JOINTS:
        low, high = limits[joint]
        unit = "" if joint == GRIPPER else " deg"
        lines.append(
            f"  {joint:<14} {positions[joint]:>8.1f}{unit}"
            f"   (range {low:.1f} to {high:.1f})"
        )
    return "\n".join(lines)


def move(robot, present, target, steps, hz, tolerance) -> dict[str, float]:
    """Walk the arm from `present` to `target`, stopping if a joint stalls.

    Returns the last position read back. A joint that falls further than
    `tolerance` behind its goal is either blocked or carrying more than it can
    hold; pressing on would trip the motor's overload protection and leave it
    ignoring commands until it is power-cycled, so stop and say so instead.
    """
    period = 1.0 / hz
    reached = present
    for goal in plan_steps(present, target, steps):
        robot.send_action({f"{joint}.pos": value for joint, value in goal.items()})
        time.sleep(period)
        reached = read_present(robot)
        behind = {
            joint: abs(reached[joint] - value)
            for joint, value in goal.items()
            if abs(reached[joint] - value) > tolerance
        }
        if behind:
            stalled = ", ".join(
                f"{joint} is {gap:.1f} behind" for joint, gap in behind.items()
            )
            raise CommandError(
                f"stopped partway: {stalled}.\n"
                "       check the joint is clear and nothing is holding it, then\n"
                "       retry. Raise the allowance with --tolerance if the arm is\n"
                "       simply carrying a load."
            )
    return reached


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="command.sh",
        description="Move the follower arm's joints. With no joint given, "
        "print where the arm is and move nothing.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="examples:\n"
        "  scripts/command.sh                        where is the arm now\n"
        "  scripts/command.sh --list                 joints and their limits\n"
        "  scripts/command.sh wrist_flex=20          one joint, in degrees\n"
        "  scripts/command.sh gripper=0              shut the gripper\n"
        "  scripts/command.sh --relative elbow_flex=5\n"
        "  scripts/command.sh --seconds 4 wrist_roll=90    slower\n",
    )
    parser.add_argument(
        "assignments",
        nargs="*",
        metavar="joint=value",
        help="where to send a joint, for example wrist_flex=20",
    )
    parser.add_argument("--port", required=True, help="serial port of the arm")
    parser.add_argument("--id", required=True, help="arm name, as in calibration/")
    parser.add_argument(
        "--calibration-dir",
        required=True,
        type=Path,
        help="folder holding <id>.json",
    )
    parser.add_argument(
        "--relative",
        action="store_true",
        help="treat each value as an offset from the present position",
    )
    parser.add_argument(
        "--seconds",
        type=float,
        default=2.0,
        help="how long the move takes (default 2)",
    )
    parser.add_argument(
        "--hz",
        type=int,
        default=30,
        help="goals sent per second (default 30)",
    )
    parser.add_argument(
        "--tolerance",
        type=float,
        default=15.0,
        help="stop if a joint falls this far behind its goal (default 15)",
    )
    parser.add_argument(
        "--release",
        action="store_true",
        help="leave the motors off at the end instead of holding the pose",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        dest="list_joints",
        help="print each joint and its limits, then exit without connecting",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        calibration = load_calibration(Path(args.calibration_dir) / f"{args.id}.json")
        limits = joint_limits(calibration)
        assignments = parse_assignments(args.assignments)
        if args.hz < 1:
            raise CommandError(f"--hz must be at least 1, not {args.hz}")
        if args.seconds < 0:
            raise CommandError(f"--seconds cannot be negative, not {args.seconds}")
    except CommandError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if args.list_joints:
        print(f"{args.id}, from {args.calibration_dir}:")
        for joint in JOINTS:
            low, high = limits[joint]
            unit = "" if joint == GRIPPER else " deg"
            print(f"  {joint:<14} {low:>8.1f} to {high:.1f}{unit}")
        return 0

    # Imported here, not at the top of the file: LeRobot pulls in torch, which
    # costs seconds, and nothing above this point needs it.
    from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig

    robot = SO101Follower(
        SO101FollowerConfig(
            port=args.port,
            id=args.id,
            calibration_dir=Path(args.calibration_dir),
            # Hold the pose after the script exits, so the arm does not drop.
            # --release asks for LeRobot's default instead.
            disable_torque_on_disconnect=args.release,
        )
    )

    try:
        # Not robot.connect(): that always runs configure with the torque off,
        # which drops a raised arm. Our connect skips it when it can, and never
        # calibrates (LeRobot's calibrate waits for ENTER, which would hang).
        configured = connect(robot)
        holding = not configured and motors_holding(robot)
    except Exception as error:
        print(f"error: cannot reach the arm on {args.port}: {error}", file=sys.stderr)
        print(
            "       check the port with scripts/find-port.sh, that the arm has\n"
            "       power, and that nothing else is holding the port.",
            file=sys.stderr,
        )
        return 1

    if configured:
        print(
            "configured the motors (first run since power-on, or a setting had\n"
            "changed); they were off while it ran, so a raised arm may have sagged"
        )

    status = 0
    try:
        present = settle(robot, holding)
        if not assignments:
            state = finish_read(robot, present, args.release, holding)
            print(f"{args.id} is at ({state}):")
            print(describe(present, limits))
            return 0

        start = start_pose(robot, present, holding)
        target = resolve_targets(start, assignments, limits, args.relative)
        steps = step_count(args.seconds, args.hz)
        named = ", ".join(f"{joint}={target[joint]:.1f}" for joint in assignments)
        print(f"moving {named} over {args.seconds:.1f}s in {steps} steps")
        reached = move(robot, start, target, steps, args.hz, args.tolerance)
        print(f"{args.id} is at:")
        print(describe(reached, limits))
    except CommandError as error:
        print(f"error: {error}", file=sys.stderr)
        status = 1
    except KeyboardInterrupt:
        print("\nstopped; the arm is holding where it is", file=sys.stderr)
        status = 130
    finally:
        robot.disconnect()
    return status


if __name__ == "__main__":
    sys.exit(main())
