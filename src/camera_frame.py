"""Save one frame from a camera, opened the way LeRobot opens it for a recording.

Usage: python src/camera_frame.py --index 0 --width 640 --height 480 --fps 30 --out frame.png

It uses LeRobot's own OpenCV camera class with the same settings that
scripts/record.sh passes, so if this works the recording sees the same image.
LeRobot raises an error when the camera cannot give the size or frame rate
asked for; the message says which one failed.
"""

import argparse
import sys
from pathlib import Path


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--index", type=int, required=True, help="camera number")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--out", type=Path, required=True, help="PNG file to write")
    return parser.parse_args(argv)


def save_frame(index, width, height, fps, out):
    """Connect to the camera, read one frame, write it to `out`, return its shape."""
    import cv2
    from lerobot.cameras.opencv import OpenCVCamera, OpenCVCameraConfig

    config = OpenCVCameraConfig(
        index_or_path=index, width=width, height=height, fps=fps
    )
    camera = OpenCVCamera(config)
    camera.connect()
    try:
        frame = camera.read()  # RGB, shape (height, width, 3)
    finally:
        camera.disconnect()
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
    return frame.shape


def main(argv=None):
    args = parse_args(argv)
    shape = save_frame(args.index, args.width, args.height, args.fps, args.out)
    print(f"saved {shape[1]}x{shape[0]} frame to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
