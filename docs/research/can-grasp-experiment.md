# Experiment: pick up a can by chat command and wrist camera

> **Status:** Complete (one run; not repeated)
> **Date:** 2026-12-06, 19:27 to 20:09 UTC. LeRobot 0.7.0, follower arm
> `follower_1`, wrist camera at 640x480.

## Question

Can the agent pick up an object with the follower arm, using only joint moves
from `scripts/command.sh` and frames from the wrist camera, while the operator
gives directions in chat? If so, what made it slow, and what would make it
faster?

## Summary

Yes, once. It took 42 minutes, 65 arm moves, 66 camera frames and 40 operator
messages, and it worked only after the operator squashed the can. Five of the
six grip attempts missed. The arm moved for 8 of the 42 minutes; the rest went
on the agent reading frames and deciding, and on the operator watching and
typing. Three things cost the most time. The agent commands joint angles, not
gripper positions. One wrist camera cannot judge distance, so the operator had
to. And the jaws seem too short for a round can: they held it only once it was
squashed.

## Definitions

- **Agent:** Claude, running in the Claude desktop app, sending the commands.
- **Operator:** the person at the desk watching the arm and typing directions.
- **Joint move:** a target angle, in degrees, for one or more motors. This is
  what `scripts/command.sh` takes.
- **Cartesian move:** a move of the gripper given as a distance in a direction,
  such as "2 cm forward".
- **Inverse kinematics (IK):** the calculation that turns a Cartesian target
  into the joint angles that reach it.
- **Lag:** how far a joint's measured angle is behind its goal.
  `scripts/command.sh` stops a move when the lag passes its tolerance, 15 by
  default (`src/arm_command.py:327`).

## Set-up

- **Arm:** the SO-101 follower, with no leader arm. The Mac has two USB-C
  ports: the follower used one and the camera the other.
- **Moves:** one `scripts/command.sh` run per move. Each run connects, reads
  the pose, walks to the target in small steps, holds, and disconnects
  (`src/arm_command.py:424`).
- **Camera:** a temporary script (not in the repo) ran in Terminal.app and
  served the latest wrist camera frame at `http://127.0.0.1:8765/frame.jpg`.
  It had to run there because the Claude desktop app cannot get macOS camera
  permission. After each move the agent saved a frame with `curl` and read it.
- **Object:** an empty drinks can, standing on the desk to the arm's left,
  about 20 cm away (the operator's estimate). The base reached it at
  `shoulder_pan` -115.5 degrees, 1.4 degrees inside the joint's limit of
  -116.9.
- **Numbers:** counted with a script from the session log, which timestamps
  every command and message.

## Results

| Measure | Value |
|---------|-------|
| Duration | 42 minutes (2,540 s) |
| Arm moves (`command.sh` runs with a target) | 65 |
| Time those runs took | 484 s in all, 7.4 s each on average, including connecting |
| Camera frames the agent read | 66 |
| Operator messages | 40 |
| Grip attempts | 6; 1 gripped |
| Times the operator moved or changed the can | 3 (moved it twice, squashed it once) |
| Times the agent's working memory filled | 1, at 20:06; the conversation was summarised to carry on |

Each move can name several joints. Across the 65 moves, `shoulder_lift` came up
28 times, `elbow_flex` 19, `shoulder_pan` 16, `wrist_flex` 12, `gripper` 12 and
`wrist_roll` 4.

### Timeline

| Time (UTC) | Minutes | What happened |
|------------|---------|---------------|
| 19:27 to 19:32 | 5 | Raise the arm and turn the base to find the can. The agent first turned the wrong way (to +20), then went left in five steps to -112. The operator's "90 degrees to your left" turned out to be -112 to -116. |
| 19:32 to 19:38 | 6 | Turn the jaws 90 degrees and approach from above: 11 small moves. Operator: "Still short", then "a fair way off". |
| 19:38 to 19:40 | 2 | The camera lead was lying on the shoulder motor. The operator stopped the agent, which raised the shoulder 10 degrees and the elbow 10. |
| 19:40 to 19:48 | 8 | Try a grab from above (wrist tilted down), then turn the wrist to put the camera on top. The operator corrected their own "left" to "right" once. |
| 19:48 to 19:55 | 7 | First three grip attempts, all missed. The operator corrected "right" to "left" once and moved the can twice. |
| 19:55 to 20:01 | 6 | Stop to fix a bug: a raised arm sank 20 degrees over three runs. Fixed in commit `e8eabaf`. |
| 20:01 to 20:05 | 4 | Grab from the side with the gripper level: two closes, both missed. The jaws closed at or just short of the can's edge. |
| 20:05 to 20:09 | 4 | The operator squashed the can. The first close gripped it (the gripper stopped at 14.7 instead of 10), and an 8-degree shoulder lift raised it. |

## Findings

### Joint moves turn every approach into a search

- The agent could not say "2 cm forward". It had to guess a mix of shoulder,
  elbow and wrist angles. In this pose, reaching out with the elbow also raises
  the gripper, so a forward move needed a shoulder lean to keep the height.
  Thirteen of the 65 moves changed two or three joints at once, each a guess at
  one gripper movement such as "forward and a bit right". The operator often
  answered with a new distance ("maybe 4 cm?", "about 5 cm").
- LeRobot 0.7.0 already contains an IK helper, `RobotKinematics`
  (`lerobot/model/kinematics.py`). The SO follower's gripper-position steps use
  it (`lerobot/robots/so_follower/robot_kinematic_processor.py`). It needs the
  `placo` package, which is not installed here, and a URDF file (a description
  of the arm's links and joints), which the LeRobot package does not include.

### The wrist camera shows direction, not distance

- One camera gives no depth. The can looked centred between the jaws while it
  sat beyond their tips. The operator gave every distance.
- The camera sits to one side of the jaws, so the jaws always show at the
  bottom right of the frame. A can in the centre of the frame is not between
  the jaws.
- The frame turns with `wrist_roll`. At -90 degrees, left in the frame is up in
  the room, so the agent had to work out the directions again after each roll.
- The camera cannot see the table under the gripper. The operator confirmed
  the lift.

### Directions had no shared reference

- "Left" meant three things: the operator's left, the arm's left, and left in
  the turned camera frame. The agent turned the base the wrong way once, and
  the operator corrected their own directions twice.

### Each move is a separate program run

- The 65 runs took 484 s of the 2,540 s. Most of the rest went on round trips:
  move, fetch a frame, read it, decide, wait for the operator.
- Connecting fresh on every run caused the sinking arm: LeRobot's set-up turned
  the motors off for about 50 register writes on each connect. Commit
  `e8eabaf` now skips that set-up when the motors already hold the right
  settings (`src/arm_command.py:230`).

### A grip shows only as lag

- The script reports nothing about contact. A close that reaches 10 is a miss;
  a close that stops short is a grip. At 14.7 against a goal of 10, the lag
  (4.7) stayed under the tolerance (15), so the agent had to compare the
  numbers itself. The motors also report their current draw (the
  `Present_Current` register), which the script does not read.

### The jaws are too short for a round can

- On both side grabs, with the can lined up in the frame, the jaws closed at or
  just short of its edge. The operator judged the jaws too short. The first
  close after the operator squashed the can gripped it. The first three misses
  came while the agent was still finding the can, so they say nothing about the
  jaws.

### Safety and set-up

- The camera lead lay on the shoulder motor mid-run. The operator caught it
  before the agent did.
- The agent depended on a camera server the operator started by hand in
  Terminal.app.
- The 66 frames filled the agent's working memory once. A longer task would
  fill it again.

## Not checked

- Whether `RobotKinematics` works on this arm. `placo` is not installed and no
  URDF was tried.
- The jaw opening, the finger length and the can's diameter.
- Repeatability: one success, not repeated.
- How the 34 minutes outside the moves split between the agent and the
  operator. Only the command times were measured.

## Recommendation

These are the author's judgement, drawn from the findings above, in order of
expected gain.

1. **Teach grasps with the leader arm, not by chat.** With a USB hub, record
   grasps by hand with `scripts/record.sh` and train a model on them. The
   operator then steers by eye, with no messages and no round trips. Keep chat
   moves for known poses: park, test a joint, reproduce a pose.
2. **Buy the USB hub.** It unblocks the leader arm (1) and a second camera (4).
   Follower, leader and two cameras make four devices for the Mac's two ports,
   so get a powered USB-C hub with at least four ports that fit their cables.
3. **Add Cartesian moves to `scripts/command.sh`**, such as
   `--move forward=2 down=1` in centimetres, using LeRobot's `RobotKinematics`.
   It needs `placo` and the SO-101 URDF. It would replace the 13 multi-joint
   guesses. Write a spec first (`/spec cartesian-moves`).
4. **Add a fixed second camera** looking down on the work area, so distance and
   height show in a frame. Tape a 5 cm grid on the desk, so the operator can
   say "B3" and the agent can turn that into a pose.
5. **Name directions from the arm's point of view** ("arm's left", "away from
   the base") and write that rule in the README.
6. **Keep one arm process running between moves.** A small local server could
   take a move and reply with the pose, each joint's lag and a frame. That
   halves the agent's tool calls (one call instead of a move plus a fetch) and
   drops the connect time from each move.
7. **Report contact in words.** Read `Present_Current` during a close and print
   "gripped" or "closed on nothing" instead of leaving the agent to compare
   numbers.
8. **Fit longer or padded jaw tips**, then retest on a round can.
9. **Tie the camera lead along the arm** with slack at each joint, and run the
   wrist through its range before each session.
10. **Send the agent smaller frames** (320x240, or a crop around the jaws) so a
    long run fits in its working memory.

What would change this: if Cartesian moves and a second camera bring a chat
grasp under 5 minutes, chat control becomes worth using for one-off tasks.

## Sources

1. Claude Code session log for 2026-12-06 (local, not in the repo): the
   timestamp of every command, frame and message. The counts above come from it.
2. `src/arm_command.py`: the move, lag and connect logic.
3. LeRobot 0.7.0 as installed: `lerobot/model/kinematics.py` and
   `lerobot/robots/so_follower/robot_kinematic_processor.py`.
4. Commit `e8eabaf`, which keeps a raised arm from sinking between runs.
5. [docs/plans/camera.md](../plans/camera.md) and
   [docs/hardware.md](../hardware.md): the camera set-up.

---

_Next step: `/spec cartesian-moves` if recommendation 3 goes ahead; the hub
unblocks steps 9 to 11 of [docs/plans/camera.md](../plans/camera.md)._
