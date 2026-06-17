#!/usr/bin/env python3
"""Run the CoBo web monitor as one managed service."""

from __future__ import annotations

import argparse
import signal
import subprocess
import sys
import time
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent
DEFAULT_DEVICE = "/dev/ttyUSB0"
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8090
DEFAULT_ROWS = 20

CHILDREN: list[subprocess.Popen[bytes]] = []
STOPPING = False


def stop_children() -> None:
    global STOPPING
    STOPPING = True
    for child in CHILDREN:
        if child.poll() is None:
            child.terminate()

    deadline = time.monotonic() + 5
    for child in CHILDREN:
        remaining = max(0.0, deadline - time.monotonic())
        try:
            child.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            child.kill()


def handle_signal(signum: int, frame: object) -> None:
    del signum, frame
    stop_children()


def start_child(name: str, command: list[str]) -> subprocess.Popen[bytes]:
    print(f"Starting {name}: {' '.join(command)}", flush=True)
    return subprocess.Popen(command, cwd=ROOT_DIR)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--device",
        action="append",
        help="serial device to connect at startup; repeat for multiple devices",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"web bind host; default: {DEFAULT_HOST}")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"web bind port; default: {DEFAULT_PORT}")
    parser.add_argument("--rows", type=int, default=DEFAULT_ROWS, help=f"default recent rows to show; default: {DEFAULT_ROWS}")
    args = parser.parse_args()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    web_cmd = [
        sys.executable,
        str(ROOT_DIR / "cobo_web_monitor.py"),
        "--host",
        args.host,
        "--port",
        str(args.port),
        "--rows",
        str(args.rows),
        "--manage-devices",
    ]
    for device in args.device or []:
        web_cmd.extend(["--connect-device", device])

    CHILDREN.append(start_child("web monitor", web_cmd))

    while not STOPPING:
        for child in CHILDREN:
            code = child.poll()
            if code is not None:
                print(f"Child process exited with code {code}", flush=True)
                stop_children()
                return code if code != 0 else 1
        time.sleep(1)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
