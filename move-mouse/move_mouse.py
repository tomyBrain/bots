#!/usr/bin/env python3
"""Nudge the mouse pointer at random intervals so web apps think you are there.

Built for keeping presence alive in Teams web (or Slack, or anything else that
watches for mouse activity). Runs headless: no window, no browser extension,
no display server connection of its own. It just asks ydotoold to inject small
pointer movements, which is indistinguishable from real input.

Typical use:

    ./move_mouse.py                      # jiggle in place every 3-240 s
    ./move_mouse.py --target 1200,300    # warp over the Teams tab, jiggle, return
    ./move_mouse.py --once -v            # one nudge, then exit
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import shutil
import signal
import subprocess
import sys
import threading
import time

LOG = logging.getLogger("move-mouse")
STOP = threading.Event()

DEFAULT_MIN = 3.0
DEFAULT_MAX = 240.0


class InputError(RuntimeError):
    """The input backend could not be used."""


def ydotool(*args: str) -> None:
    """Run one ydotool command, raising InputError with its message on failure."""
    cmd = ["ydotool", *args]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as exc:
        raise InputError(f"cannot run ydotool: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
        raise InputError(f"{' '.join(cmd)}: {detail}")


def cursor_position() -> tuple[int, int] | None:
    """Current pointer position, if the compositor can tell us (Hyprland only)."""
    if not shutil.which("hyprctl"):
        return None
    try:
        proc = subprocess.run(
            ["hyprctl", "-j", "cursorpos"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout)
        return int(data["x"]), int(data["y"])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return None


class Jiggler:
    def __init__(self, args: argparse.Namespace) -> None:
        self.distance = args.distance
        self.target = args.target
        self.spread = args.spread
        self.restore = not args.no_restore
        self.with_key = args.with_key
        self.dry_run = args.dry_run

    def _ydotool(self, *args: str) -> None:
        if self.dry_run:
            LOG.debug("would run: ydotool %s", " ".join(args))
            return
        ydotool(*args)

    def _absolute(self, x: int, y: int) -> None:
        self._ydotool("mousemove", "-a", str(x), str(y))

    def tick(self) -> None:
        """One nudge: walk a small closed loop, returning where we started."""
        origin = cursor_position() if (self.restore or self.target) else None

        if self.target is not None:
            x = self.target[0] + random.randint(-self.spread, self.spread)
            y = self.target[1] + random.randint(-self.spread, self.spread)
            self._absolute(x, y)

        # A closed loop, so the pointer ends up where it began even when the
        # compositor cannot report the position (no hyprctl / no Hyprland).
        dx = random.choice((-1, 1)) * random.randint(1, self.distance)
        dy = random.choice((-1, 1)) * random.randint(1, self.distance)
        loop = [(dx, 0), (0, dy), (-dx, 0), (0, -dy)]
        if random.random() < 0.5:
            loop.reverse()

        for step_x, step_y in loop:
            self._ydotool("mousemove", str(step_x), str(step_y))
            if not self.dry_run:
                time.sleep(random.uniform(0.02, 0.08))

        if self.with_key:
            # Shift press/release: a harmless keyboard signal for the focused
            # window. Keyboard activity is a stronger presence cue than motion.
            self._ydotool("key", "42:1", "42:0")

        if origin is not None and self.restore:
            self._absolute(*origin)


def parse_target(value: str) -> tuple[int, int]:
    try:
        x_str, y_str = value.replace(" ", "").split(",")
        return int(x_str), int(y_str)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected X,Y (e.g. 1200,300)") from exc


def sleep_until(deadline: float) -> bool:
    """Sleep until deadline, waking early on SIGINT/SIGTERM. True if not stopped."""
    while not STOP.is_set():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return True
        STOP.wait(min(remaining, 0.5))
    return False


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="move_mouse.py",
        description="Jiggle the mouse at random intervals to keep presence active.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--min", type=float, default=DEFAULT_MIN, metavar="SECS",
                   help="shortest wait between nudges")
    p.add_argument("--max", type=float, default=DEFAULT_MAX, metavar="SECS",
                   help="longest wait between nudges (keep under 300 for Teams)")
    p.add_argument("--distance", type=int, default=4, metavar="PX",
                   help="how far the pointer wanders, in pixels")
    p.add_argument("--target", type=parse_target, metavar="X,Y",
                   help="screen point to warp to before each nudge, e.g. over "
                        "the Teams tab (prevents mouse events missing the page)")
    p.add_argument("--spread", type=int, default=10, metavar="PX",
                   help="random offset around --target")
    p.add_argument("--no-restore", action="store_true",
                   help="leave the pointer where it ends instead of returning")
    p.add_argument("--with-key", action="store_true",
                   help="also send a Shift keypress to the focused window")
    p.add_argument("--once", action="store_true", help="nudge once, then exit")
    p.add_argument("--dry-run", action="store_true",
                   help="log what would happen without moving anything")
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )

    if args.min <= 0:
        LOG.error("--min must be greater than 0")
        return 2
    if args.max < args.min:
        LOG.error("--max (%s) must be >= --min (%s)", args.max, args.min)
        return 2
    if args.distance < 1:
        LOG.error("--distance must be at least 1 pixel")
        return 2

    if not args.dry_run:
        if not shutil.which("ydotool"):
            LOG.error("ydotool not found. Install it (Arch: pacman -S ydotool) "
                      "and make sure ydotoold is running.")
            return 1
        try:
            ydotool("mousemove", "0", "0")  # probes the daemon socket
        except InputError as exc:
            LOG.error("%s", exc)
            LOG.error("Is ydotoold running for this user? "
                      "Arch: systemctl --user enable --now ydotool")
            return 1

    jiggler = Jiggler(args)

    signal.signal(signal.SIGINT, lambda *_: STOP.set())
    signal.signal(signal.SIGTERM, lambda *_: STOP.set())

    where = f"target {args.target[0]},{args.target[1]}" if args.target else "in place"
    LOG.info("starting: every %g-%gs, %s, distance %dpx%s%s",
             args.min, args.max, where, args.distance,
             ", with keypress" if args.with_key else "",
             ", dry run" if args.dry_run else "")

    while not STOP.is_set():
        try:
            jiggler.tick()
            LOG.debug("nudged")
        except InputError as exc:
            LOG.error("%s", exc)
            return 1

        if args.once:
            break

        delay = random.uniform(args.min, args.max)
        LOG.info("next nudge in %.1fs", delay)
        if not sleep_until(time.monotonic() + delay):
            break

    LOG.info("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
