#!/usr/bin/env python3
"""
Riff robot — delivers a guitar lick after every echo hit.

The predictive-echo cycle chooses where to stand; surprise and the risk
divisor d colour the lick (safer / lower surprise → tighter blues box,
higher surprise → wider bends and more notes). The sound card has already
been restarted by OptimusEars.listen() before the riff is emitted.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import numpy as np

from kit.chassis import EchoChassis, labeled_mission


# A minor pentatonic, then a wider colour tone for high-surprise bars
_BOX = [220.00, 261.63, 293.66, 329.63, 392.00, 440.00]  # A3 C4 D4 E4 G4 A4
_WIDE = _BOX + [493.88, 523.25]  # + B4 C5


def _pluck(freq: float, dur: float, sr: int, rng: np.random.Generator) -> np.ndarray:
    """Karplus–Strong plucked string (circular buffer)."""
    period = max(2, int(sr / freq))
    buf = rng.uniform(-1.0, 1.0, period)
    n = max(period, int(sr * dur))
    out = np.empty(n)
    decay = 0.996
    i0 = 0
    for i in range(n):
        i1 = (i0 + 1) % period
        avg = decay * 0.5 * (buf[i0] + buf[i1])
        out[i] = buf[i0]
        buf[i0] = avg
        i0 = i1
    fade = min(80, n // 20)
    out[:fade] *= np.linspace(0.0, 1.0, fade)
    return out


def compose_lick(
    cycle: int,
    surprise: float,
    d: float,
    sr: int = 16_000,
) -> tuple[np.ndarray, List[str], str]:
    """Return (pcm, note names, key label) for this echo cycle."""
    rng = np.random.default_rng(1000 + cycle)
    scale = _WIDE if surprise >= 0.25 else _BOX
    n_notes = 6 if surprise < 0.15 else (8 if surprise < 0.4 else 10)
    # higher d (closer obstacle) → shorter notes, tighter timing
    beat = 0.22 / max(d, 1.0)
    names = ["A", "C", "D", "E", "G", "A", "B", "C"]
    freqs = []
    labels = []
    for i in range(n_notes):
        idx = int(rng.integers(0, len(scale)))
        # resolve toward the tonic every 4th hit
        if i % 4 == 3:
            idx = 0
        freqs.append(scale[idx])
        labels.append(names[idx] + ("'" if idx >= 5 else ""))
    chunks = []
    for i, f in enumerate(freqs):
        dur = beat * (1.6 if i % 3 == 2 else 1.0)
        note = _pluck(f, dur, sr, rng)
        rest = np.zeros(int(sr * beat * 0.15))
        chunks.extend([note, rest])
    pcm = np.concatenate(chunks)
    peak = float(np.max(np.abs(pcm))) or 1.0
    key = "A minor pentatonic" + (" + colour" if scale is _WIDE else "")
    return pcm / peak * 0.9, labels, key


class RiffRobot(EchoChassis):
    kind = "riff"
    banner = "RIFF ROBOT"

    def __init__(self, name: str = "Riff-01", **kwargs):
        kwargs.setdefault(
            "mission",
            labeled_mission("stage_marks", ["intro", "verse", "break", "outro"]),
        )
        super().__init__(name, **kwargs)
        self.licks: List[Path] = []

    def deliver(self, frame: Dict[str, Any], status: Any) -> Dict[str, Any]:
        surprise = float(frame.get("last_surprise") or 0.0)
        d = float(frame.get("last_d") or 1.0)
        pcm, notes, key = compose_lick(self.cycle, surprise, d, self.sound.sample_rate)
        stem = f"riff_cycle_{self.cycle:04d}"
        wav = self.sound.emit(pcm, stem)
        self.licks.append(wav)
        spoken = f"riff delivered cycle {self.cycle}"
        voice_wav = self.speak(spoken, stem=f"riff_announce_{self.cycle:04d}")
        return {
            "riff": {
                "wav": str(wav),
                "announce": str(voice_wav),
                "notes": notes,
                "key": key,
                "n_notes": len(notes),
            }
        }

    def render_delivery(self, frame: Dict[str, Any]) -> None:
        r = frame.get("riff") or {}
        tab = "  ".join(r.get("notes") or [])
        print(f"  riff          {r.get('key')}  [{r.get('n_notes')} notes]")
        print(f"  tab           {tab}")
        print(f"  delivered     {Path(r['wav']).name if r.get('wav') else '—'}")
