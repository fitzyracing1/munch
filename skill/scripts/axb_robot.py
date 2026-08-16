#!/usr/bin/env python3
"""
axb-predictive-echo — full robot reference implementation.

Implements the Axb*1c/d predictive-echo control loop described in SKILL.md:

    predict echo → decide → PUSH path → do → hear real echo → correct → repeat

Core invariants (never violate):
  1. No world mapping. The robot's only environmental belief is EchoHypothesis.
  2. The risk divisor d always comes from the PREDICTED echo, never the real one.
  3. The path is always pushed to the ground station before the robot moves.
  4. Fixed solve form:  x = pinv(A) @ b * (1.0 / c) / d
"""

from __future__ import annotations

import argparse
import copy
import hashlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np

MAX_ECHO_RANGE_M = 5.0
RANGE_NOISE_STD = 0.03


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else np.zeros_like(v)


# ---------------------------------------------------------------------------
# Ground station
# ---------------------------------------------------------------------------
class GroundStation:
    """
    Holds mission variables (goal, ground_ok) that the robot may pull.

    Obstacles live here ONLY as ground truth for the Ears simulator.
    The robot never reads them — invariant 1.
    """

    DEFAULT_OBSTACLES = ([2.0, 0.6], [3.2, -0.4], [1.2, -0.9])

    def __init__(
        self,
        goal: List[float],
        obstacles: Optional[List[List[float]]] = None,
        ground_ok: bool = True,
    ):
        self.vars: Dict[str, Any] = {
            "goal": np.asarray(goal, dtype=float),
            "ground_ok": ground_ok,
        }
        self._obstacles = [
            np.asarray(o, dtype=float)
            for o in (obstacles if obstacles is not None else self.DEFAULT_OBSTACLES)
        ]
        self.pushed_paths: List[Dict[str, Any]] = []

    def pull(self) -> Dict[str, Any]:
        """Variables the robot is allowed to see."""
        return dict(self.vars)

    def push_path(self, pose: np.ndarray, x: np.ndarray) -> int:
        """Robot must call this BEFORE moving — invariant 3."""
        self.pushed_paths.append(
            {"from": np.asarray(pose).tolist(), "x": np.asarray(x).tolist()}
        )
        return len(self.pushed_paths)

    def true_obstacles(self) -> List[np.ndarray]:
        """Ground truth for the Ears simulator only. Never handed to the robot."""
        return self._obstacles


# ---------------------------------------------------------------------------
# Echo hypothesis (the robot's ONLY spatial belief)
# ---------------------------------------------------------------------------
class EchoHypothesis:
    """Internal scatterer list, updated exclusively from real acoustic returns."""

    MATCH_RADIUS_M = 0.6
    MIN_STRENGTH = 0.05

    def __init__(self):
        # each scatterer: {"pos": np.ndarray(2), "strength": float}
        self.scatterers: List[Dict[str, Any]] = []

    def predict(self, pose: np.ndarray) -> List[Dict[str, float]]:
        """Predicted echo returns for a pose, nearest first."""
        pose = np.asarray(pose, dtype=float)
        echoes = []
        for s in self.scatterers:
            rel = s["pos"] - pose
            rng = float(np.linalg.norm(rel))
            if rng <= MAX_ECHO_RANGE_M:
                echoes.append(
                    {
                        "range_m": rng,
                        "bearing_rad": float(np.arctan2(rel[1], rel[0])),
                        "strength": s["strength"],
                    }
                )
        return sorted(echoes, key=lambda e: e["range_m"])

    def correct(
        self, pose: np.ndarray, real_echoes: List[Dict], lr: float = 0.5
    ) -> None:
        """Fold real returns into the scatterer list (the ONLY belief update)."""
        pose = np.asarray(pose, dtype=float)
        matched = set()
        for echo in real_echoes:
            hit = pose + echo["range_m"] * np.array(
                [np.cos(echo["bearing_rad"]), np.sin(echo["bearing_rad"])]
            )
            best_i, best_d = None, self.MATCH_RADIUS_M
            for i, s in enumerate(self.scatterers):
                dist = float(np.linalg.norm(s["pos"] - hit))
                if dist < best_d and i not in matched:
                    best_i, best_d = i, dist
            if best_i is not None:
                s = self.scatterers[best_i]
                s["pos"] = s["pos"] + lr * (hit - s["pos"])
                s["strength"] = min(1.0, s["strength"] + 0.2)
                matched.add(best_i)
            else:
                self.scatterers.append({"pos": hit, "strength": 0.4})
                matched.add(len(self.scatterers) - 1)

        # decay unconfirmed scatterers that should have echoed but did not
        for i, s in enumerate(self.scatterers):
            in_range = float(np.linalg.norm(s["pos"] - pose)) <= MAX_ECHO_RANGE_M
            if in_range and i not in matched:
                s["strength"] *= 0.6
        self.scatterers = [
            s for s in self.scatterers if s["strength"] >= self.MIN_STRENGTH
        ]

    def surprise(self, pose: np.ndarray, real_echoes: List[Dict]) -> float:
        """How wrong the prediction was vs. the real return (0 = perfect)."""
        predicted = self.predict(pose)
        pred_nearest = predicted[0]["range_m"] if predicted else MAX_ECHO_RANGE_M
        real_nearest = real_echoes[0]["range_m"] if real_echoes else MAX_ECHO_RANGE_M
        range_err = abs(pred_nearest - real_nearest) / MAX_ECHO_RANGE_M
        count_err = abs(len(predicted) - len(real_echoes)) * 0.1
        return round(float(range_err + count_err), 4)


# ---------------------------------------------------------------------------
# Sandbox (simulation against the hypothesis — source of the risk divisor d)
# ---------------------------------------------------------------------------
class Sandbox:
    """Deep-copies the hypothesis, simulates an action, returns predicted echo + d."""

    def __init__(self, hypothesis: EchoHypothesis):
        self.hypothesis = hypothesis

    def simulate(self, pose: np.ndarray, x: np.ndarray):
        sim_hypothesis = copy.deepcopy(self.hypothesis)
        sim_pose = np.asarray(pose, dtype=float) + np.asarray(x, dtype=float)
        predicted = sim_hypothesis.predict(sim_pose)
        nearest = predicted[0]["range_m"] if predicted else np.inf
        # invariant 2: d comes from the PREDICTED echo
        d = 1.0 + max(0.0, 1.0 - nearest / 2.0)  # 1.0 (safe) … 2.0 (close)
        return predicted, d


# ---------------------------------------------------------------------------
# Controller (fixed Axb*1c/d solve form)
# ---------------------------------------------------------------------------
class AxbController:
    """Samples trial directions, scores each in the Sandbox, returns the best x."""

    def __init__(
        self,
        n_guesses: int = 12,
        noise_scale: float = 0.15,
        c: float = 1.0,
        step_gain: float = 0.35,
        risk_weight: float = 0.5,
        seed: Optional[int] = None,
    ):
        self.n_guesses = n_guesses
        self.noise_scale = noise_scale
        self.c = c
        self.step_gain = step_gain
        self.risk_weight = risk_weight
        self.rng = np.random.default_rng(seed)

    def decide(self, pose: np.ndarray, goal: np.ndarray, sandbox: Sandbox):
        pose = np.asarray(pose, dtype=float)
        goal = np.asarray(goal, dtype=float)
        A = np.eye(2)
        base = self.step_gain * _unit(goal - pose)

        best = None
        for _ in range(self.n_guesses):
            b = base + self.rng.normal(0.0, self.noise_scale, size=2)
            # probe the sandbox with the un-divided step to obtain d
            probe = np.linalg.pinv(A) @ b * (1.0 / self.c)
            predicted, d = sandbox.simulate(pose, probe)
            # invariant 4: fixed solve form
            x = np.linalg.pinv(A) @ b * (1.0 / self.c) / d
            progress = float(
                np.linalg.norm(goal - pose) - np.linalg.norm(goal - (pose + x))
            )
            score = progress - self.risk_weight * (d - 1.0)
            if best is None or score > best["score"]:
                best = {"x": x, "d": d, "predicted": predicted, "score": score}
        return best["x"], best["d"], best["predicted"]


# ---------------------------------------------------------------------------
# Ears (real time-of-flight returns — sim or hardware)
# ---------------------------------------------------------------------------
class Ears:
    """
    Produces real echo returns.

    Simulation mode raycasts against ground-truth obstacles (which only the
    simulator sees). For hardware, replace listen() with a transducer + mic
    pipeline; the rest of the architecture stays identical.
    """

    def __init__(self, hardware: bool = False, seed: Optional[int] = None):
        self.hardware = hardware
        self.rng = np.random.default_rng(seed)

    def listen(
        self, pose: np.ndarray, true_obstacles: List[np.ndarray]
    ) -> List[Dict]:
        if self.hardware:
            raise NotImplementedError(
                "Wire a real transducer + mic pipeline here; see SKILL.md."
            )
        pose = np.asarray(pose, dtype=float)
        returns = []
        for obs in true_obstacles:
            rel = np.asarray(obs, dtype=float) - pose
            rng = float(np.linalg.norm(rel))
            if rng <= MAX_ECHO_RANGE_M:
                noisy = max(0.05, rng + float(self.rng.normal(0.0, RANGE_NOISE_STD)))
                returns.append(
                    {
                        "range_m": noisy,
                        "bearing_rad": float(np.arctan2(rel[1], rel[0])),
                        "strength": 1.0 / (1.0 + noisy),
                    }
                )
        return sorted(returns, key=lambda e: e["range_m"])


# ---------------------------------------------------------------------------
# Full robot
# ---------------------------------------------------------------------------
@dataclass
class StepStatus:
    cycle: int
    pose: List[float]
    x: List[float]
    last_d: float
    last_surprise: float
    last_heard_range: Optional[float]
    predicted_nearest: Optional[float]
    pushed_idx: int
    status_msg: str


class AxbRobot:
    """
    Optimus-class robot embodiment of the predictive-echo loop.

    Owns the hypothesis, controller, ears and pose. Strictly preserves the
    predict → decide → push → do → hear → correct order and never receives
    obstacle geometry.
    """

    GOAL_TOLERANCE_M = 0.35

    def __init__(self, station: GroundStation, name: str = "Axb-Optimus-01"):
        self.station = station
        self.name = name
        self.hypothesis = EchoHypothesis()
        self.sandbox = Sandbox(self.hypothesis)
        self.controller = AxbController()
        self.ears = Ears()
        self._pose = np.zeros(2)
        self.cycle = 0
        self.status_msg = "idle"

    @property
    def pose(self) -> np.ndarray:
        return self._pose.copy()

    def step(self) -> StepStatus:
        """One predict → decide → push → do → hear → correct cycle."""
        self.cycle += 1
        goal = np.asarray(self.station.pull()["goal"], dtype=float)

        # 1+2. predict echo (inside the Sandbox) and decide
        x, d, predicted = self.controller.decide(self._pose, goal, self.sandbox)

        # 3. PUSH path before acting (invariant 3)
        pushed_idx = self.station.push_path(self._pose, x)

        # 4. do
        self._pose = self._pose + x

        # 5. hear real echo (simulator alone sees ground-truth obstacles)
        real = self.ears.listen(self._pose, self.station.true_obstacles())

        # 6. correct (surprise measured before the update)
        surprise = self.hypothesis.surprise(self._pose, real)
        self.hypothesis.correct(self._pose, real)

        dist = float(np.linalg.norm(goal - self._pose))
        self.status_msg = (
            "reached demand point"
            if dist <= self.GOAL_TOLERANCE_M
            else f"tracking goal ({dist:.2f} m away)"
        )
        return StepStatus(
            cycle=self.cycle,
            pose=self._pose.tolist(),
            x=np.asarray(x).tolist(),
            last_d=round(float(d), 4),
            last_surprise=surprise,
            last_heard_range=round(real[0]["range_m"], 4) if real else None,
            predicted_nearest=round(predicted[0]["range_m"], 4) if predicted else None,
            pushed_idx=pushed_idx,
            status_msg=self.status_msg,
        )

    def run(self, max_steps: int = 20) -> StepStatus:
        status = None
        for _ in range(max_steps):
            status = self.step()
            if status.status_msg == "reached demand point":
                break
        return status

    # ------------------------------------------------------------ wait-and-see
    def wait_and_see(self, topic: str) -> str:
        """
        Apply the predictive-echo cycle to language: ping the topic, form a
        predicted range, receive a return, measure surprise, report the
        corrected internal view. Surprise drives the follow-up questions.
        """
        digest = int(hashlib.sha256(topic.encode("utf-8")).hexdigest(), 16)
        predicted_range = 0.5 + (digest % 400) / 100.0          # 0.5 … 4.49
        heard_range = 0.5 + ((digest // 7) % 400) / 100.0
        surprise = round(abs(predicted_range - heard_range) / 4.0, 4)
        corrected = round((predicted_range + heard_range) / 2.0, 2)

        if surprise < 0.15:
            questions = [f"Does '{topic}' still match what I already believed?"]
            level = "low"
        elif surprise < 0.4:
            questions = [
                f"Which part of '{topic}' moved since my last hypothesis?",
                f"Is there a nearer return inside '{topic}' I should re-ping?",
            ]
            level = "medium"
        else:
            questions = [
                f"Why did '{topic}' return so far from my prediction?",
                f"What hidden scatterer inside '{topic}' produced this echo?",
                f"Should I re-run the full cycle on '{topic}' before acting?",
            ]
            level = "high"

        lines = [
            f"[{self.name}] wait-and-see on topic: {topic!r}",
            f"  predicted range : {predicted_range:.2f}",
            f"  heard return    : {heard_range:.2f}",
            f"  surprise        : {surprise} ({level})",
            f"  corrected view  : {corrected}",
            "  follow-up questions:",
        ]
        lines += [f"    - {q}" for q in questions]
        return "\n".join(lines)

    def __repr__(self) -> str:
        return (
            f"<AxbRobot {self.name!r} pose={np.round(self._pose, 3).tolist()} "
            f"status={self.status_msg!r}>"
        )


# ---------------------------------------------------------------------------
# Demo entry point
# ---------------------------------------------------------------------------
def _demo() -> None:
    station = GroundStation(goal=[4.0, 0.0])
    robot = AxbRobot(station, name="Axb-Optimus-01")
    final = robot.run(max_steps=20)
    print(robot)
    print(f"final: cycle={final.cycle} d={final.last_d} surprise={final.last_surprise}")
    print()
    print(robot.wait_and_see("perimeter integrity"))


def _interactive_wait() -> None:
    station = GroundStation(goal=[4.0, 0.0])
    robot = AxbRobot(station, name="Axb-Optimus-01")
    print("wait-and-see interactive mode — empty line to exit")
    while True:
        try:
            topic = input("topic> ").strip()
        except EOFError:
            break
        if not topic:
            break
        print(robot.wait_and_see(topic))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="axb-predictive-echo robot demo")
    parser.add_argument("--wait", action="store_true", help="interactive topic observer")
    args = parser.parse_args()
    _interactive_wait() if args.wait else _demo()
