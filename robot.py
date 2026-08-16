#!/usr/bin/env python3
"""
Thin wrapper around OptimusClass.

    python robot.py                 # patrol demo
    python robot.py --cycles 6      # shorter run
    python robot.py --wait "topic"  # single wait-and-see ping
"""

from __future__ import annotations

import argparse

from optimus.core import OptimusClass


def main() -> None:
    parser = argparse.ArgumentParser(description="Optimus-class robot demo")
    parser.add_argument("--name", default="Optimus-01")
    parser.add_argument("--cycles", type=int, default=14)
    parser.add_argument("--wait", metavar="TOPIC", help="run one wait-and-see ping")
    args = parser.parse_args()

    bot = OptimusClass(name=args.name)
    if args.wait:
        print(bot.wait_and_see(args.wait))
    else:
        bot.run(max_cycles=args.cycles, stop_on_mission_complete=True)
        bot.summary()


if __name__ == "__main__":
    main()
