#!/usr/bin/env python3
"""
Fleet entry point.

    python robot.py                 # patrol demo (OptimusClass)
    python robot.py patrol
    python robot.py riff
    python robot.py sun
    python robot.py munch           # robot chef — GOOD MUNCH TABLE
    python robot.py scribe          # read AI, write software, speak it
    python robot.py goals           # write / correct / commit goals
    python robot.py fleet           # all specialists
    python robot.py sun --live      # pull Open-Meteo UV if the network allows
    python robot.py --wait "topic"  # wait-and-see on the selected robot
"""

from __future__ import annotations

import argparse
from typing import List

from fleet.goals import GoalsRobot
from fleet.munch import MunchRobot
from fleet.riff import RiffRobot
from fleet.scribe import ScribeRobot
from fleet.sun import SunRobot
from optimus.core import OptimusClass

SPECIALISTS = ("riff", "sun", "munch", "scribe", "goals")
ROBOTS = ("patrol",) + SPECIALISTS


def _build(kind: str, name: str, live: bool = False):
    if kind == "patrol":
        return OptimusClass(name=name or "Optimus-01")
    if kind == "riff":
        return RiffRobot(name=name or "Riff-01")
    if kind == "sun":
        return SunRobot(name=name or "Sun-01", live=live)
    if kind == "munch":
        return MunchRobot(name=name or "Munch-01")
    if kind == "scribe":
        return ScribeRobot(name=name or "Scribe-01")
    if kind == "goals":
        return GoalsRobot(name=name or "Goals-01")
    raise SystemExit(f"unknown robot {kind!r} — choose from {', '.join(ROBOTS)}")


def _cycles_default(kind: str, requested: int | None) -> int:
    if requested is not None:
        return requested
    return {
        "patrol": 14,
        "riff": 4,
        "sun": 8,
        "munch": 4,
        "scribe": 8,
        "goals": 6,
    }[kind]


def run_one(kind: str, name: str, cycles: int, live: bool, wait: str | None) -> None:
    bot = _build(kind, name, live=live)
    if wait:
        print(bot.wait_and_see(wait))
        return
    stop = kind == "patrol"
    if hasattr(bot, "run"):
        bot.run(max_cycles=cycles, stop_on_mission_complete=stop)
    bot.summary()


def run_fleet(cycles: int | None, live: bool) -> None:
    print("#" * 58)
    print("  AXB FLEET  —  specialists on predictive-echo")
    print("  echo hit → sound-card restart  ·  skill untouched")
    print("#" * 58)
    for kind in SPECIALISTS:
        n = _cycles_default(kind, cycles)
        print()
        run_one(kind, "", n, live=live, wait=None)


def main(argv: List[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Optimus-class predictive-echo robots")
    parser.add_argument(
        "robot",
        nargs="?",
        default="patrol",
        choices=ROBOTS + ("fleet",),
        help="which robot to run (default: patrol)",
    )
    parser.add_argument("--name", default="", help="override robot name")
    parser.add_argument("--cycles", type=int, default=None)
    parser.add_argument("--wait", metavar="TOPIC", help="one wait-and-see ping")
    parser.add_argument(
        "--live",
        action="store_true",
        help="sun robot: try Open-Meteo for live UV instead of the clear-sky model",
    )
    args = parser.parse_args(argv)

    if args.robot == "fleet":
        run_fleet(args.cycles, live=args.live)
        return
    run_one(
        args.robot,
        args.name,
        _cycles_default(args.robot, args.cycles),
        live=args.live,
        wait=args.wait,
    )


if __name__ == "__main__":
    main()
