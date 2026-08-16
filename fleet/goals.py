#!/usr/bin/env python3
"""
Goals robot — writes goals.

Each echo cycle predicts what the next written goal should be, hears the
real progress (range, surprise, remaining distance), and corrects the
goal board. Committed goals are pushed onto the mission so the chassis
actually drives toward what was written.

    predict goal → PUSH path → do → hear echo → write / correct goal

The sound card has already been restarted by OptimusEars.listen() before
the goal is written and spoken.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from kit.chassis import EchoChassis, labeled_mission
from optimus.paths import ARTIFACTS_DIR

GOALS_DIR = ARTIFACTS_DIR / "goals"


@dataclass
class WrittenGoal:
    gid: str
    title: str
    why: str
    target: List[float]
    status: str  # draft | refined | committed | done
    strength: float
    cycle: int
    d: float
    surprise: float

    def heading_deg(self, pose: np.ndarray) -> float:
        delta = np.asarray(self.target, dtype=float) - np.asarray(pose, dtype=float)
        return float((np.degrees(np.arctan2(delta[1], delta[0])) + 360.0) % 360.0)

    def remaining_m(self, pose: np.ndarray) -> float:
        return float(np.linalg.norm(np.asarray(self.target) - np.asarray(pose)))


@dataclass
class GoalHypothesis:
    """The robot's only belief about what it is trying to achieve."""

    board: List[WrittenGoal] = field(default_factory=list)
    next_id: int = 1

    def active(self) -> Optional[WrittenGoal]:
        for g in reversed(self.board):
            if g.status != "done":
                return g
        return None

    def predict(self, pose: np.ndarray, waypoint: np.ndarray, d: float, surprise: float) -> str:
        """What kind of write the sandbox expects this cycle."""
        current = self.active()
        if current is None:
            return "draft"
        remaining = current.remaining_m(pose)
        if current.status == "committed":
            return "done" if remaining <= 0.35 else "hold"
        if surprise >= 0.25:
            return "split"
        # close enough to the written target and the echo is stable → lock it
        if remaining <= 0.7 and surprise < 0.15:
            return "commit"
        return "refine"

    def write(
        self,
        action: str,
        pose: np.ndarray,
        waypoint: np.ndarray,
        label: str,
        d: float,
        surprise: float,
        heard_range: Optional[float],
        cycle: int,
    ) -> WrittenGoal:
        pose = np.asarray(pose, dtype=float)
        waypoint = np.asarray(waypoint, dtype=float)
        current = self.active()

        if action == "draft" or current is None:
            goal = self._new(
                title=f"Reach {label}",
                why=f"first write; demand point is {label}",
                target=waypoint.tolist(),
                status="draft",
                d=d,
                surprise=surprise,
                cycle=cycle,
            )
            self.board.append(goal)
            return goal

        if action == "split":
            # nearer intermediate mark — high surprise means the far goal was wrong
            near = pose + 0.45 * (waypoint - pose)
            current.status = "done"
            current.strength *= 0.5
            goal = self._new(
                title=f"Near mark before {label}",
                why=(
                    f"surprise {surprise:.3f} was high; split {current.gid} "
                    f"into a nearer target (heard range {heard_range})"
                ),
                target=np.round(near, 3).tolist(),
                status="draft",
                d=d,
                surprise=surprise,
                cycle=cycle,
            )
            self.board.append(goal)
            return goal

        if action == "commit":
            current.status = "committed"
            current.strength = min(1.0, current.strength + 0.4)
            current.why = (
                f"echo stable (surprise {surprise:.3f}, d {d:.2f}); "
                f"lock {current.gid} and drive it"
            )
            current.cycle = cycle
            current.d = d
            current.surprise = surprise
            return current

        if action == "hold":
            current.cycle = cycle
            current.d = d
            current.surprise = surprise
            current.why = f"holding committed {current.gid}; {current.remaining_m(pose):.2f} m left"
            return current

        if action == "done":
            current.status = "done"
            current.why = f"target reached at cycle {cycle}"
            current.strength = 1.0
            current.cycle = cycle
            if float(np.linalg.norm(waypoint - pose)) > 0.2:
                goal = self._new(
                    title=f"Finish {label}",
                    why=f"{current.gid} done; continue to {label}",
                    target=waypoint.tolist(),
                    status="draft",
                    d=d,
                    surprise=surprise,
                    cycle=cycle,
                )
                self.board.append(goal)
                return goal
            return current

        # refine: slide the target toward the waypoint, cap step by d
        step = (waypoint - pose) * (0.55 / max(d, 1.0))
        target = pose + step
        current.title = f"Close on {label}"
        current.target = np.round(target, 3).tolist()
        current.status = "refined"
        current.why = (
            f"d={d:.2f} sets step size; remaining "
            f"{float(np.linalg.norm(waypoint - pose)):.2f} m to {label}"
        )
        current.strength = min(1.0, current.strength + 0.15)
        current.cycle = cycle
        current.d = d
        current.surprise = surprise
        return current

    def _new(self, **kwargs) -> WrittenGoal:
        gid = f"G{self.next_id}"
        self.next_id += 1
        return WrittenGoal(gid=gid, strength=0.4, **kwargs)

    def render_board(self, pose: np.ndarray) -> str:
        lines = ["# WRITTEN GOALS", ""]
        if not self.board:
            lines.append("_no goals written yet_")
            return "\n".join(lines)
        for g in self.board:
            remain = 0.0 if g.status == "done" else g.remaining_m(pose)
            head = g.heading_deg(pose)
            lines += [
                f"## {g.gid}  {g.title}",
                f"- status   : {g.status}",
                f"- target   : [{g.target[0]:.3f}, {g.target[1]:.3f}]",
                f"- remaining: {remain:.2f} m  heading {head:.0f}°",
                f"- strength : {g.strength:.2f}  d={g.d:.2f}  surprise={g.surprise:.3f}",
                f"- why      : {g.why}",
                f"- cycle    : {g.cycle}",
                "",
            ]
        return "\n".join(lines)


class GoalsRobot(EchoChassis):
    kind = "goals"
    banner = "GOALS ROBOT  (writes goals)"

    def __init__(self, name: str = "Goals-01", **kwargs):
        kwargs.setdefault(
            "mission",
            labeled_mission("goal_board", ["draft", "refine", "commit", "handoff"]),
        )
        super().__init__(name, **kwargs)
        self.hypothesis = GoalHypothesis()
        self.written_files: List[Path] = []
        self.demands = [
            np.asarray(wp.position, dtype=float).copy() for wp in self.mission.waypoints
        ]
        GOALS_DIR.mkdir(parents=True, exist_ok=True)
        self.board_path = GOALS_DIR / "GOALS.md"
        self.log_path = GOALS_DIR / "goals.jsonl"

    def deliver(self, frame: Dict[str, Any], status: Any) -> Dict[str, Any]:
        pose = np.asarray(self.body.pose, dtype=float)
        idx = min(self.mission.current_idx, max(0, len(self.demands) - 1))
        demand = self.demands[idx] if self.demands else pose.copy()
        label = self.mission.status().get("current_label") or "demand point"
        d = float(frame.get("last_d") or 1.0)
        surprise = float(frame.get("last_surprise") or 0.0)
        heard = frame.get("last_heard_range")

        predicted_action = self.hypothesis.predict(pose, demand, d, surprise)
        goal = self.hypothesis.write(
            predicted_action, pose, demand, label, d, surprise, heard, self.cycle
        )

        # Push the written target into the live mission — the next echo cycle
        # drives toward what this robot just wrote (invariant 3: path is pushed).
        if goal.status != "done" and self.mission.waypoints:
            wp_idx = min(self.mission.current_idx, len(self.mission.waypoints) - 1)
            self.mission.waypoints[wp_idx].position = np.asarray(goal.target, dtype=float)
            self.station.vars["goal"] = np.asarray(goal.target, dtype=float)
            self.station.vars["written_goal"] = goal.title

        board = self.hypothesis.render_board(pose)
        cycle_path = GOALS_DIR / f"goal_{self.cycle:04d}.md"
        cycle_path.write_text(
            f"# {goal.gid} — {goal.title}\n\n"
            f"- status : {goal.status}\n"
            f"- target : {goal.target}\n"
            f"- why    : {goal.why}\n"
            f"- action : {predicted_action}\n",
            encoding="utf-8",
        )
        self.board_path.write_text(board, encoding="utf-8")
        record = asdict(goal)
        record["action"] = predicted_action
        record["pose"] = pose.tolist()
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        self.written_files.append(cycle_path)

        spoken = f"wrote goal {goal.gid} {goal.status}"
        voice_wav = self.speak(spoken, stem=f"goals_announce_{self.cycle:04d}")
        return {
            "goals": {
                "action": predicted_action,
                "goal": record,
                "board": board,
                "cycle_file": str(cycle_path),
                "board_file": str(self.board_path),
                "announce": str(voice_wav),
            }
        }

    def render_delivery(self, frame: Dict[str, Any]) -> None:
        g = frame.get("goals") or {}
        goal = g.get("goal") or {}
        print(f"  write         {g.get('action')}  →  {goal.get('gid')} [{goal.get('status')}]")
        print(f"  title         {goal.get('title')}")
        print(f"  why           {goal.get('why')}")
        print(f"  file          {Path(g['cycle_file']).name if g.get('cycle_file') else '—'}")
        print()
        for line in (g.get("board") or "").splitlines():
            print(f"  {line}")
