#!/usr/bin/env python3
"""
EchoChassis — shared Optimus-class body for every specialist robot.

Owns the predictive-echo skill (read-only) and the virtual sound card.
Core rule, same as OptimusClass:

    Every time the cycle hits echo → restart the virtual sound card.

Subclasses implement deliver() to produce their product (riff, sun
advice, munch table, spoken software, written goals) AFTER the hear step.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from optimus.body import BodyState
from optimus.mission import Mission, Waypoint, default_patrol
from optimus.paths import AUDIO_DIR, LOG_DIR, SIM_ROOT, SKILL_ROOT
from optimus.sensors import GroundScan, IMU, OptimusEars
from optimus.telemetry import Telemetry

sys.path.insert(0, str(SKILL_ROOT))
from scripts.axb_robot import AxbRobot as SkillAxbRobot, GroundStation

sys.path.insert(0, str(SIM_ROOT))
from virtual_sound_card import VirtualSoundCard

from .voice import Voice


class EchoChassis:
    """Optimus-class chassis. Skill untouched. Sound card restarts on echo."""

    kind = "chassis"
    banner = "ECHO CHASSIS"

    def __init__(
        self,
        name: str,
        goal: Optional[List[float]] = None,
        mission: Optional[Mission] = None,
        probe_net: bool = False,
        pause_s: float = 0.0,
        device_name: Optional[str] = None,
    ):
        self.name = name
        self.probe_net = probe_net
        self.pause_s = pause_s
        self.station = GroundStation(goal=goal or [4.0, 0.0])
        self.sound = VirtualSoundCard(
            out_dir=AUDIO_DIR / self.kind,
            device_name=device_name or self.kind[:8],
        )
        self.body = BodyState()
        self.imu = IMU()
        self.ground = GroundScan()
        self.telemetry = Telemetry(log_dir=LOG_DIR / self.kind)
        self.mission = mission or default_patrol()
        self.voice = Voice(sample_rate=self.sound.sample_rate)

        self._skill = SkillAxbRobot(self.station, name=name)
        self._skill.ears = OptimusEars(self.sound)
        self._skill._pose = self.body.pose.copy()

        self.cycle = 0
        self.internet_ok_count = 0
        self.last_delivery: Dict[str, Any] = {}

    # ------------------------------------------------------------------ hooks
    def deliver(self, frame: Dict[str, Any], status: Any) -> Dict[str, Any]:
        """Subclass: produce this robot's product after the echo hit."""
        return {}

    def render_delivery(self, frame: Dict[str, Any]) -> None:
        """Subclass: print the product for this cycle."""
        return

    # ------------------------------------------------------------------ API
    def restart(self, reset_mission: bool = True, reset_body: bool = True) -> Dict[str, Any]:
        print(f"\n[{self.kind}] RESTART — {self.name}")
        wav = self.sound.restart()
        if reset_body:
            self.body = BodyState()
            self.imu = IMU()
            self._skill._pose = self.body.pose.copy()
        if reset_mission:
            self.mission.current_idx = 0
            self.mission.complete = False
        self.cycle = 0
        self.internet_ok_count = 0
        self.telemetry = Telemetry(log_dir=LOG_DIR / self.kind)
        self._skill.ears = OptimusEars(self.sound)
        print(f"[{self.kind}] sound card restarted → {Path(wav).name}")
        return {
            "action": "restart",
            "name": self.name,
            "kind": self.kind,
            "sound_hits": self.sound.hits,
            "wav": str(wav),
        }

    def speak(self, text: str, stem: Optional[str] = None) -> Path:
        """Render `text` through the robot voice and emit it on the sound card."""
        pcm = self.voice.render(text)
        label = stem or f"{self.kind}_speak_{self.cycle:04d}"
        path = self.sound.emit(pcm, label)
        side = path.with_suffix(".txt")
        side.write_text(text + "\n", encoding="utf-8")
        return path

    def wait_and_see(self, topic: str) -> str:
        self.sound.restart()
        return self._skill.wait_and_see(topic)

    def step(self) -> Dict[str, Any]:
        self.cycle += 1
        t0 = time.time()

        goal = self.mission.current_goal()
        if goal is not None:
            self.station.vars["goal"] = np.asarray(goal, dtype=float)

        net: Dict[str, Any] = {"ok": False, "skipped": True}
        if self.probe_net:
            from optimus.core import probe_internet

            net = probe_internet()
            if net.get("ok"):
                self.internet_ok_count += 1

        scan = self.ground.update(self.station.pull(), self.body.pose)

        pose_before = self.body.pose.copy()
        status = self._skill.step()  # ears.listen → sound.restart()
        pose_after = np.asarray(status.pose) if hasattr(status, "pose") else self._skill._pose
        self.body.step_kinematics(pose_after - pose_before)
        self.imu.update(self.body.pose, self.body.velocity)
        self.mission.advance_if_reached(self.body.pose)

        frame: Dict[str, Any] = {
            "cycle": self.cycle,
            "kind": self.kind,
            "name": self.name,
            "status_msg": getattr(status, "status_msg", str(status)),
            "last_d": getattr(status, "last_d", None),
            "last_surprise": getattr(status, "last_surprise", None),
            "last_heard_range": getattr(status, "last_heard_range", None),
            "body": self.body.as_dict(),
            "imu": self.imu.as_dict(),
            "ground_scan": scan,
            "mission": self.mission.status(),
            "sound_hits": self.sound.hits,
            "last_wav": str(self._skill.ears.last_wav) if self._skill.ears.last_wav else None,
            "internet": net,
            "dt_s": round(time.time() - t0, 3),
        }
        extra = self.deliver(frame, status) or {}
        frame.update(extra)
        self.last_delivery = extra
        self.telemetry.record(frame)
        return frame

    def run(self, max_cycles: int = 8, stop_on_mission_complete: bool = True) -> List[Dict]:
        print("=" * 58)
        print(f"  {self.banner}  —  {self.name}")
        print("  skill untouched · echo hit → sound-card restart")
        print("=" * 58)
        results = []
        for _ in range(max_cycles):
            frame = self.step()
            results.append(frame)
            self._print_cycle(frame)
            self.render_delivery(frame)
            if stop_on_mission_complete and self.mission.complete:
                break
            if self.pause_s:
                time.sleep(self.pause_s)
        return results

    def _print_cycle(self, frame: Dict[str, Any]) -> None:
        print(f"\n{'\u2500'*58}")
        print(f"  {self.name}  [{self.kind}]  cycle {frame['cycle']}")
        print(f"{'\u2500'*58}")
        print(f"  pose          {np.round(frame['body']['pose'], 3)}")
        print(f"  d / surprise  {frame['last_d']} / {frame['last_surprise']}")
        print(
            f"  sound hits    {frame['sound_hits']}   "
            f"wav → {Path(frame['last_wav']).name if frame['last_wav'] else '—'}"
        )
        m = frame["mission"]
        print(
            f"  mission       {m['name']}  [{m['current_idx']}/{m['total']}]  "
            f"{m.get('current_label') or ('COMPLETE' if m['complete'] else '')}"
        )

    def summary(self) -> None:
        print(f"\n{'='*58}")
        print(f"  {self.banner} SUMMARY  —  {self.name}")
        print(f"{'='*58}")
        print(f"  Cycles              : {self.cycle}")
        print(f"  Sound-card restarts : {self.sound.hits}")
        print(f"  Mission             : {self.mission.status()}")
        print(f"  Final pose          : {np.round(self.body.pose, 3)}")
        print(f"  Telemetry log       : {self.telemetry.log_path}")
        print(f"  Audio dir           : {self.sound.out_dir}")
        print(f"  Voice lines         : {len(self.voice.transcript)}")
        print(f"  restart() available : yes (always restarts sound card)")
        print(f"{'='*58}\n")


def labeled_mission(name: str, labels: List[str], spacing: float = 1.2) -> Mission:
    """Build a short linear mission whose waypoints are just named stage marks."""
    return Mission(
        name=name,
        waypoints=[
            Waypoint(np.array([(i + 1) * spacing, 0.0]), label)
            for i, label in enumerate(labels)
        ],
    )
