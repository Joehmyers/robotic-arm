"""Tests for src/arm_command.py, the joint-command logic.

These run against the committed calibration file and need no arm attached.
"""

import json
import math
from pathlib import Path

import pytest

import arm_command

REPO_ROOT = Path(__file__).resolve().parent.parent
CALIBRATION = REPO_ROOT / "calibration" / "follower_1.json"

# LeRobot's own conversion, from `_normalize` in lerobot/motors/motors_bus.py.
# The tests compare against this rather than against numbers typed by hand, so
# a change in either formula shows up here.
MAX_RES = 4095


def lerobot_degrees(tick: float, range_min: int, range_max: int) -> float:
    mid = (range_min + range_max) / 2
    return (tick - mid) * 360 / MAX_RES


@pytest.fixture
def calibration() -> dict:
    return arm_command.load_calibration(CALIBRATION)


@pytest.fixture
def limits(calibration: dict) -> dict:
    return arm_command.joint_limits(calibration)


@pytest.fixture
def present() -> dict:
    """A plausible present position: every joint at the middle of its travel."""
    return dict.fromkeys(arm_command.BODY_JOINTS, 0.0) | {"gripper": 50.0}


def test_load_calibration_reads_every_joint(calibration):
    assert set(calibration) == set(arm_command.JOINTS)
    assert calibration["shoulder_pan"]["range_min"] == 689


def test_load_calibration_rejects_a_missing_file(tmp_path):
    with pytest.raises(arm_command.CommandError, match="no calibration file"):
        arm_command.load_calibration(tmp_path / "absent.json")


def test_load_calibration_rejects_a_file_missing_a_joint(tmp_path):
    partial = tmp_path / "partial.json"
    partial.write_text(
        json.dumps({"shoulder_pan": {"range_min": 0, "range_max": 4095}})
    )
    with pytest.raises(arm_command.CommandError, match="lacks"):
        arm_command.load_calibration(partial)


def test_joint_limits_match_lerobots_conversion(calibration, limits):
    for joint in arm_command.BODY_JOINTS:
        entry = calibration[joint]
        low, high = limits[joint]
        assert low == pytest.approx(
            lerobot_degrees(entry["range_min"], entry["range_min"], entry["range_max"])
        )
        assert high == pytest.approx(
            lerobot_degrees(entry["range_max"], entry["range_min"], entry["range_max"])
        )


def test_joint_limits_full_turn_wrist_roll_spans_a_half_turn_each_way(limits):
    # follower_1.json records wrist_roll as 0..4095, a full turn.
    assert limits["wrist_roll"] == pytest.approx((-180.0, 180.0))


def test_joint_limits_shoulder_pan_from_its_recorded_range(limits):
    # 689..3349 ticks, so 1330 ticks each way: 1330 * 360 / 4095 degrees.
    reach = 1330 * 360 / MAX_RES
    assert limits["shoulder_pan"] == pytest.approx((-reach, reach))


def test_joint_limits_gripper_is_a_percentage(limits):
    assert limits["gripper"] == (0.0, 100.0)


def test_parse_assignments_reads_name_and_value():
    assert arm_command.parse_assignments(["wrist_flex=20", "gripper=50.5"]) == {
        "wrist_flex": 20.0,
        "gripper": 50.5,
    }


def test_parse_assignments_accepts_a_negative_value():
    assert arm_command.parse_assignments(["shoulder_pan=-15"]) == {
        "shoulder_pan": -15.0
    }


@pytest.mark.parametrize("token", ["wrist_flex", "wrist_flex=", "=20", "wrist_flex=up"])
def test_parse_assignments_rejects_a_malformed_token(token):
    with pytest.raises(arm_command.CommandError):
        arm_command.parse_assignments([token])


def test_parse_assignments_rejects_a_repeated_joint():
    with pytest.raises(arm_command.CommandError, match="twice"):
        arm_command.parse_assignments(["wrist_flex=10", "wrist_flex=20"])


def test_resolve_targets_rejects_an_unknown_joint(present, limits):
    with pytest.raises(arm_command.CommandError, match="elbow"):
        arm_command.resolve_targets(present, {"elbow": 10.0}, limits)


def test_resolve_targets_rejects_a_target_past_the_calibrated_range(present, limits):
    # The degrees branch of LeRobot's `_unnormalize` does not clamp, so this
    # check is the only thing standing between a typo and the hard stop.
    with pytest.raises(arm_command.CommandError, match="outside"):
        arm_command.resolve_targets(present, {"wrist_flex": 500.0}, limits)


def test_resolve_targets_names_the_limit_it_refused(present, limits):
    with pytest.raises(arm_command.CommandError) as caught:
        arm_command.resolve_targets(present, {"gripper": 120.0}, limits)
    assert "100" in str(caught.value)


def test_resolve_targets_accepts_a_value_on_the_limit(present, limits):
    target = arm_command.resolve_targets(present, {"gripper": 100.0}, limits)
    assert target["gripper"] == 100.0


def test_resolve_targets_keeps_the_joints_you_did_not_name(present, limits):
    target = arm_command.resolve_targets(present, {"wrist_flex": 20.0}, limits)
    assert target["wrist_flex"] == 20.0
    for joint in arm_command.JOINTS:
        if joint != "wrist_flex":
            assert target[joint] == present[joint]


def test_resolve_targets_relative_adds_to_the_present_position(limits):
    present = dict.fromkeys(arm_command.BODY_JOINTS, 0.0) | {"gripper": 50.0}
    present["wrist_flex"] = 10.0
    target = arm_command.resolve_targets(
        present, {"wrist_flex": 5.0}, limits, relative=True
    )
    assert target["wrist_flex"] == 15.0


def test_resolve_targets_relative_still_checks_the_range(limits):
    present = dict.fromkeys(arm_command.BODY_JOINTS, 0.0) | {"gripper": 50.0}
    present["wrist_roll"] = 179.0
    with pytest.raises(arm_command.CommandError, match="outside"):
        arm_command.resolve_targets(present, {"wrist_roll": 5.0}, limits, relative=True)


def test_plan_steps_ends_exactly_on_target(present, limits):
    target = arm_command.resolve_targets(present, {"wrist_flex": 20.0}, limits)
    steps = arm_command.plan_steps(present, target, 10)
    assert len(steps) == 10
    assert steps[-1] == target


def test_plan_steps_first_step_is_a_small_move_from_the_present_position(
    present, limits
):
    target = arm_command.resolve_targets(present, {"wrist_flex": 20.0}, limits)
    steps = arm_command.plan_steps(present, target, 10)
    # A tenth of the way, not the whole way: this is what stops the lurch.
    assert steps[0]["wrist_flex"] == pytest.approx(2.0)


def test_plan_steps_rises_monotonically_to_the_target(present, limits):
    target = arm_command.resolve_targets(present, {"wrist_flex": 20.0}, limits)
    reached = [
        step["wrist_flex"] for step in arm_command.plan_steps(present, target, 8)
    ]
    assert reached == sorted(reached)
    assert all(math.isfinite(value) for value in reached)


def test_plan_steps_with_one_step_goes_straight_there(present, limits):
    target = arm_command.resolve_targets(present, {"wrist_flex": 20.0}, limits)
    assert arm_command.plan_steps(present, target, 1) == [target]


def test_plan_steps_rejects_a_step_count_below_one(present):
    with pytest.raises(arm_command.CommandError):
        arm_command.plan_steps(present, present, 0)


def test_step_count_from_seconds_and_hz():
    assert arm_command.step_count(2.0, 30) == 60
    assert arm_command.step_count(0.0, 30) == 1  # never zero steps


class RecordingArm:
    """Stands in for a LeRobot robot and records the order of the calls.

    LeRobot is a third-party package, not a module of this repo, and the point
    of these tests is the order `settle` and `engage` do things in. Nothing
    else reproduces that order without an arm on the desk.
    """

    def __init__(self, positions: dict[str, float]):
        self.positions = dict(positions)
        self.calls: list = []
        self.bus = self._Bus(self)

    class _Bus:
        def __init__(self, arm: "RecordingArm"):
            self.arm = arm

        def disable_torque(self):
            self.arm.calls.append("disable_torque")

        def enable_torque(self):
            self.arm.calls.append("enable_torque")

    def get_observation(self) -> dict[str, float]:
        self.calls.append("read")
        return {f"{joint}.pos": value for joint, value in self.positions.items()}

    def send_action(self, action: dict[str, float]) -> dict[str, float]:
        self.calls.append(
            ("send", {k.removesuffix(".pos"): v for k, v in action.items()})
        )
        return action


def test_settle_frees_the_motors_before_reading(present):
    arm = RecordingArm(present)
    assert arm_command.settle(arm) == present
    # Reading first would report the pose the motors are holding, not the
    # pose the arm is actually in.
    assert arm.calls == ["disable_torque", "read"]


def test_settle_returns_every_joint(present):
    arm = RecordingArm(present)
    assert set(arm_command.settle(arm)) == set(arm_command.JOINTS)


def test_settle_ignores_camera_frames(present):
    arm = RecordingArm(present)
    original = arm.get_observation
    arm.calls.clear()

    def with_camera():
        return original() | {"front": "an image"}

    arm.get_observation = with_camera
    assert arm_command.settle(arm) == present


def test_engage_sets_the_goal_before_switching_the_motors_on(present):
    arm = RecordingArm(present)
    arm_command.engage(arm, present)
    assert [call if isinstance(call, str) else call[0] for call in arm.calls] == [
        "send",
        "enable_torque",
    ]


def test_engage_holds_the_present_pose_rather_than_a_stale_goal(present):
    arm = RecordingArm(present)
    arm_command.engage(arm, present)
    sent = next(call[1] for call in arm.calls if call[0] == "send")
    assert sent == present


def test_a_read_holds_the_pose_by_default(present):
    arm = RecordingArm(present)
    state = arm_command.finish_read(arm, present, release=False)
    # Dropping an arm a previous move raised is the one outcome worth ruling
    # out, so a bare read switches the motors on at the pose it just read.
    assert [call if isinstance(call, str) else call[0] for call in arm.calls] == [
        "send",
        "enable_torque",
    ]
    assert "holding" in state


def test_a_read_that_holds_sends_the_pose_it_read(present):
    arm = RecordingArm(present)
    arm_command.finish_read(arm, present, release=False)
    sent = next(call[1] for call in arm.calls if call[0] == "send")
    assert sent == present


def test_a_read_with_release_leaves_the_motors_off(present):
    arm = RecordingArm(present)
    state = arm_command.finish_read(arm, present, release=True)
    assert arm.calls == []
    assert "off" in state


# --- connecting without dropping a raised arm --------------------------------
#
# LeRobot's `connect` runs `configure` with the torque off, and `settle` used
# to switch it off again to read the pose. A raised arm sagged under its own
# weight in both gaps, about 20 degrees at the shoulder over three runs on
# 2026-12-06. These tests pin down when the torque may go off.


class _Definition:
    operating_modes = {"position": 0, "velocity": 1}


class _Motor:
    model = "sts3215"


class _Config:
    position_p_coefficient = 16
    position_i_coefficient = 0
    position_d_coefficient = 32


class ConfiguredArm(RecordingArm):
    """A RecordingArm whose bus also holds the registers `configure` writes."""

    def __init__(self, positions: dict[str, float]):
        super().__init__(positions)
        self.config = _Config()
        self.bus = self._RegisterBus(self)
        self.registers = {
            (name, motor): value
            for (name, motor), value in arm_command.configure_settings(self).items()
        }
        for motor in arm_command.JOINTS:
            self.registers[("Phase", motor)] = 0
            self.registers[("Torque_Enable", motor)] = 1
            # Under load a holding joint sits a little short of its goal.
            self.registers[("Goal_Position", motor)] = positions[motor] + 3.0

    def configure(self):
        self.calls.append("configure")

    class _RegisterBus(RecordingArm._Bus):
        motors = {joint: _Motor() for joint in arm_command.JOINTS}

        def connect(self):
            self.arm.calls.append("connect")

        def read(self, name, motor, normalize=True):
            return self.arm.registers[(name, motor)]

        def sync_read(self, name, motors=None, normalize=True):
            return {motor: self.arm.registers[(name, motor)] for motor in self.motors}

        def _has_register(self, motor, name):
            return True

        def _definition(self, motor):
            return _Definition()


def test_connect_skips_configure_when_the_motors_hold_the_settings(present):
    arm = ConfiguredArm(present)
    assert arm_command.connect(arm) is False
    # No configure means no torque_disabled block, so a raised arm never drops.
    assert arm.calls == ["connect"]


def test_connect_configures_when_a_setting_differs(present):
    arm = ConfiguredArm(present)
    arm.registers[("P_Coefficient", "elbow_flex")] = 32
    assert arm_command.connect(arm) is True
    assert arm.calls == ["connect", "configure"]


def test_connect_configures_when_the_gripper_limit_differs(present):
    arm = ConfiguredArm(present)
    # A power cycle can reset the gripper's torque cap; it must come back.
    arm.registers[("Max_Torque_Limit", "gripper")] = 1000
    assert arm_command.connect(arm) is True


def test_connect_configures_when_the_phase_bit_is_set(present):
    arm = ConfiguredArm(present)
    arm.registers[("Phase", "wrist_roll")] = 0x10
    assert arm_command.connect(arm) is True


def test_motors_holding_when_every_motor_is_on(present):
    arm = ConfiguredArm(present)
    assert arm_command.motors_holding(arm) is True


def test_motors_not_holding_when_one_motor_is_off(present):
    arm = ConfiguredArm(present)
    arm.registers[("Torque_Enable", "gripper")] = 0
    assert arm_command.motors_holding(arm) is False


def test_settle_keeps_holding_motors_on(present):
    arm = ConfiguredArm(present)
    assert arm_command.settle(arm, holding=True) == present
    # The arm is standing at its goal, so switching it off would only drop it.
    assert arm.calls == ["read"]


def test_settle_still_frees_motors_that_are_not_holding(present):
    arm = ConfiguredArm(present)
    assert arm_command.settle(arm, holding=False) == present
    assert arm.calls == ["disable_torque", "read"]


# --- holding without ratcheting down -----------------------------------------
#
# A loaded joint holds a few degrees short of its goal. Rewriting the goal to
# that sagged reading on every run lowered the shoulder about 2.5 degrees per
# run on 2026-12-06. A holding arm's goal must only change during a move.


def test_a_read_leaves_a_holding_arm_alone(present):
    arm = ConfiguredArm(present)
    state = arm_command.finish_read(arm, present, release=False, holding=True)
    assert arm.calls == []
    assert "holding" in state


def test_a_read_still_engages_an_arm_that_was_not_holding(present):
    arm = ConfiguredArm(present)
    arm_command.finish_read(arm, present, release=False, holding=False)
    assert [c if isinstance(c, str) else c[0] for c in arm.calls] == [
        "send",
        "enable_torque",
    ]


def test_a_holding_arm_moves_from_its_goal_not_its_sagged_reading(present):
    arm = ConfiguredArm(present)
    start = arm_command.start_pose(arm, present, holding=True)
    assert start == {joint: value + 3.0 for joint, value in present.items()}
    # Nothing is written: the motors already hold that goal.
    assert arm.calls == []


def test_an_arm_that_was_not_holding_moves_from_where_it_stands(present):
    arm = ConfiguredArm(present)
    start = arm_command.start_pose(arm, present, holding=False)
    assert start == present
    sent = next(call[1] for call in arm.calls if call[0] == "send")
    assert sent == present
