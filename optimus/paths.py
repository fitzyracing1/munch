#!/usr/bin/env python3
"""
Path resolution for the Optimus layer.

Everything defaults to living inside this repository so the robot runs
anywhere after a plain clone. Overridable via environment variables:

  AXB_SKILL_ROOT     — root of the axb-predictive-echo skill
  AXB_ARTIFACTS_DIR  — where audio + telemetry artifacts are written
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

_LEGACY_SKILL_ROOT = Path("/home/workdir/.grok/skills/axb-predictive-echo")


def _resolve_skill_root() -> Path:
    env = os.environ.get("AXB_SKILL_ROOT")
    if env:
        return Path(env)
    local = REPO_ROOT / "skill"
    if (local / "scripts" / "axb_robot.py").exists():
        return local
    return _LEGACY_SKILL_ROOT


SKILL_ROOT = _resolve_skill_root()
SIM_ROOT = REPO_ROOT / "sim"

ARTIFACTS_DIR = Path(os.environ.get("AXB_ARTIFACTS_DIR", REPO_ROOT / "artifacts"))
AUDIO_DIR = ARTIFACTS_DIR / "audio"
LOG_DIR = ARTIFACTS_DIR / "logs"
