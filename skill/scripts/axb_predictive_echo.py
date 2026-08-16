#!/usr/bin/env python3
"""
axb-predictive-echo — pure control-loop reference.

Runs the bare predict → decide → PUSH → do → hear → correct cycle with no
robot embodiment, printing one line per cycle. See axb_robot.py for the full
AxbRobot with wait-and-see mode.
"""

from __future__ import annotations

import numpy as np

try:
    from scripts.axb_robot import (
        AxbController,
        Ears,
        EchoHypothesis,
        GroundStation,
        Sandbox,
    )
except ImportError:  # executed directly from inside scripts/
    from axb_robot import (
        AxbController,
        Ears,
        EchoHypothesis,
        GroundStation,
        Sandbox,
    )


def run_loop(goal=(4.0, 0.0), max_cycles: int = 20) -> np.ndarray:
    station = GroundStation(goal=list(goal))
    hypothesis = EchoHypothesis()
    sandbox = Sandbox(hypothesis)
    controller = AxbController()
    ears = Ears()
    pose = np.zeros(2)

    print(f"{'cyc':>3}  {'pose':<20} {'d':>6} {'surprise':>8}  status")
    for cycle in range(1, max_cycles + 1):
        target = np.asarray(station.pull()["goal"], dtype=float)

        # predict + decide (d comes from the sandbox's PREDICTED echo)
        x, d, _predicted = controller.decide(pose, target, sandbox)

        # PUSH before moving
        station.push_path(pose, x)

        # do
        pose = pose + x

        # hear + correct
        real = ears.listen(pose, station.true_obstacles())
        surprise = hypothesis.surprise(pose, real)
        hypothesis.correct(pose, real)

        dist = float(np.linalg.norm(target - pose))
        done = dist <= 0.35
        status = "reached demand point" if done else f"{dist:.2f} m to goal"
        print(
            f"{cycle:>3}  {np.round(pose, 3).tolist()!s:<20} "
            f"{d:>6.3f} {surprise:>8.4f}  {status}"
        )
        if done:
            break
    return pose


if __name__ == "__main__":
    run_loop()
