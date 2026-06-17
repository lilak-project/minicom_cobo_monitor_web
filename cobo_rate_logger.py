#!/usr/bin/env python3
"""Read CoBo serial output and append rate samples to a CSV file."""

from __future__ import annotations

import argparse
import csv
import os
import re
import select
import signal
import sys
import termios
from datetime import datetime, timezone
from pathlib import Path


RATE_RE = re.compile(
    r">>>\s*"
    r"(?P<mbps>\d+(?:\.\d+)?)\s*Mb/s\s+"
    r"(?P<intr_s>\d+(?:\.\d+)?)\s*intr/s\s+"
    r"(?P<intr>\d+)\s*intr\.\s+"
    r"(?P<mem_pct>\d+(?:\.\d+)?)%\s*mem\.\s*occupied\s*;\s*"
    r"(?P<run_time>.*?)\s+since\b",
    re.IGNORECASE,
)

CSV_FIELDS = [
    "timestamp_utc",
    "mbps",
    "intr_per_s",
    "total_intr",
    "mem_occupied_pct",
    "run_time",
    "run_time_seconds",
    "raw_line",
]

BAUD_RATES = {
    50: termios.B50,
    75: termios.B75,
    110: termios.B110,
    134: termios.B134,
    150: termios.B150,
    200: termios.B200,
    300: termios.B300,
    600: termios.B600,
    1200: termios.B1200,
    1800: termios.B1800,
    2400: termios.B2400,
    4800: termios.B4800,
    9600: termios.B9600,
    19200: termios.B19200,
    38400: termios.B38400,
    57600: termios.B57600,
    115200: termios.B115200,
    230400: termios.B230400,
}

STOP = False
DEFAULT_DEVICE = "/dev/ttyUSB0"
DEFAULT_BAUD = 115200


def handle_stop(signum: int, frame: object) -> None:
    del signum, frame
    global STOP
    STOP = True


def parse_duration_seconds(value: str) -> int | None:
    total = 0.0
    found = False
    for amount, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([A-Za-z]+)", value):
        found = True
        number = float(amount)
        unit = unit.lower()
        if unit.startswith("day") or unit == "d":
            total += number * 86400
        elif unit.startswith("hour") or unit in {"h", "hr", "hrs"}:
            total += number * 3600
        elif unit.startswith("min") or unit == "m":
            total += number * 60
        elif unit.startswith("sec") or unit == "s":
            total += number
    return int(total) if found else None


def configure_serial(fd: int, baud: int) -> None:
    baud_const = BAUD_RATES.get(baud)
    if baud_const is None:
        supported = ", ".join(str(rate) for rate in sorted(BAUD_RATES))
        raise ValueError(f"unsupported baud rate {baud}; supported rates: {supported}")

    attrs = termios.tcgetattr(fd)
    attrs[0] = 0
    attrs[1] = 0
    attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[3] = 0
    attrs[4] = baud_const
    attrs[5] = baud_const
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 10
    termios.tcsetattr(fd, termios.TCSANOW, attrs)


def iter_serial_lines(device: str, baud: int = DEFAULT_BAUD) -> object:
    fd = os.open(device, os.O_RDWR | os.O_NOCTTY)
    try:
        configure_serial(fd, baud)
        buffer = bytearray()

        while not STOP:
            readable, _, _ = select.select([fd], [], [], 1.0)
            if not readable:
                continue

            chunk = os.read(fd, 4096)
            if not chunk:
                continue

            buffer.extend(chunk)
            while b"\n" in buffer or b"\r" in buffer:
                newline_positions = [
                    pos for pos in (buffer.find(b"\n"), buffer.find(b"\r")) if pos >= 0
                ]
                newline_at = min(newline_positions)
                line = bytes(buffer[:newline_at])
                del buffer[: newline_at + 1]
                while buffer[:1] in (b"\n", b"\r"):
                    del buffer[:1]
                yield line.decode("utf-8", errors="replace").strip()
    finally:
        os.close(fd)


def open_csv(path: Path) -> tuple[object, csv.DictWriter]:
    path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = path.exists() and path.stat().st_size > 0
    csv_file = path.open("a", newline="", encoding="utf-8")
    writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS)
    if not file_exists:
        writer.writeheader()
        csv_file.flush()
    return csv_file, writer


def parse_rate_line(line: str) -> dict[str, object] | None:
    match = RATE_RE.search(line)
    if not match:
        return None

    run_time = " ".join(match.group("run_time").split())
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mbps": float(match.group("mbps")),
        "intr_per_s": float(match.group("intr_s")),
        "total_intr": int(match.group("intr")),
        "mem_occupied_pct": float(match.group("mem_pct")),
        "run_time": run_time,
        "run_time_seconds": parse_duration_seconds(run_time),
        "raw_line": line,
    }


def discover_serial_devices() -> list[str]:
    candidates: list[str] = []
    for pattern in ("/dev/ttyUSB*",):
        candidates.extend(str(path) for path in sorted(Path("/").glob(pattern.lstrip("/"))))

    seen = set()
    devices = []
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        devices.append(candidate)
    return devices


def print_serial_devices(devices: list[str]) -> None:
    if not devices:
        print("No serial devices found.")
        print(f"Default device is still: {DEFAULT_DEVICE}")
        return

    print("Available serial devices:")
    for index, device in enumerate(devices, start=1):
        target = ""
        if Path(device).is_symlink():
            target = f" -> {Path(device).resolve()}"
        default_marker = " (default)" if device == DEFAULT_DEVICE else ""
        print(f"  {index}. {device}{target}{default_marker}")


def select_serial_device() -> str:
    devices = discover_serial_devices()
    print_serial_devices(devices)
    if not devices:
        return DEFAULT_DEVICE

    while True:
        answer = input(f"Select device [1-{len(devices)}] or press Enter for {DEFAULT_DEVICE}: ")
        answer = answer.strip()
        if not answer:
            return DEFAULT_DEVICE
        if answer.isdigit() and 1 <= int(answer) <= len(devices):
            return devices[int(answer) - 1]
        print("Invalid selection.")


def safe_run_name(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", value):
        raise ValueError("--run may contain only letters, numbers, dots, dashes, and underscores")
    return value


def safe_device_name(device: str) -> str:
    name = Path(device).name or device
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_")
    return name or "device"


def resolve_output_path(output: str | None, run: str | None, device: str) -> Path:
    if output:
        return Path(output)
    device_name = safe_device_name(device)
    if run:
        return Path.cwd() / "data" / f"cobo_rate_{device_name}_{safe_run_name(run)}.csv"
    return Path.cwd() / "data" / f"cobo_rate_{device_name}.csv"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--device",
        help="serial device to read directly; skips interactive selection",
    )
    parser.add_argument(
        "--select-device",
        action="store_true",
        help="show available /dev/ttyUSB* devices and choose one interactively; default behavior",
    )
    parser.add_argument(
        "--list-devices",
        "--list-device",
        action="store_true",
        dest="list_devices",
        help="print available serial devices and exit",
    )
    parser.add_argument(
        "--output",
        help="CSV file to append parsed rate samples to; default: $PWD/data/cobo_rate_{device}.csv",
    )
    parser.add_argument(
        "--run",
        help="run id used for the default output path: $PWD/data/cobo_rate_{device}_{run}.csv",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="do not print matched rate lines to stdout",
    )
    args = parser.parse_args()

    if args.list_devices:
        print_serial_devices(discover_serial_devices())
        return 0

    device = args.device if args.device else select_serial_device()

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    output_path = resolve_output_path(args.output, args.run, device)
    csv_file, writer = open_csv(output_path)
    with csv_file:
        for line in iter_serial_lines(device):
            row = parse_rate_line(line)
            if row is None:
                continue

            writer.writerow(row)
            csv_file.flush()
            os.fsync(csv_file.fileno())

            if not args.quiet:
                print(line, flush=True)

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"cobo-rate-logger: {exc}", file=sys.stderr)
        raise SystemExit(1)
