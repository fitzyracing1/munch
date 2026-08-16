#!/usr/bin/env python3
"""
Virtual sound card for the Optimus layer.

Core rule (owned by the Optimus layer, not the skill):
  Every time the cycle hits echo → restart the virtual sound card.

restart() power-cycles the device, increments the hit counter and emits a
short boot-ping WAV so every restart leaves a verifiable artifact on disk.
"""

from __future__ import annotations

import wave
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np

_DEFAULT_OUT_DIR = Path(__file__).resolve().parents[1] / "artifacts" / "audio"


class VirtualSoundCard:
    """Simulated audio device that can be restarted on demand."""

    def __init__(
        self,
        out_dir: Optional[Path] = None,
        sample_rate: int = 16_000,
        device_name: str = "vsc0",
    ):
        self.out_dir = Path(out_dir or _DEFAULT_OUT_DIR)
        self.sample_rate = sample_rate
        self.device_name = device_name
        self.state = "cold"
        self.hits = 0
        self.last_wav: Optional[Path] = None

    def restart(self) -> Path:
        """
        Power-cycle the card: down → up, bump the hit counter, write the
        boot ping. Returns the path of the WAV written for this restart.
        """
        self.state = "down"
        self.hits += 1
        self.last_wav = self._write_boot_ping()
        self.state = "ready"
        return self.last_wav

    def emit(self, signal: np.ndarray, stem: str) -> Path:
        """
        Write a payload WAV (riff, speech, ping). Does NOT count as a restart —
        only echo-hit restart() bumps the hit counter.
        """
        sig = np.asarray(signal, dtype=float).ravel()
        if sig.size == 0:
            sig = np.zeros(1)
        peak = float(np.max(np.abs(sig))) or 1.0
        if peak > 1.0:
            sig = sig / peak
        pcm = (np.clip(sig, -1.0, 1.0) * 32767 * 0.9).astype(np.int16)

        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / f"{stem}.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self.sample_rate)
            wav.writeframes(pcm.tobytes())
        return path

    def status(self) -> Dict[str, Any]:
        return {
            "device": self.device_name,
            "state": self.state,
            "hits": self.hits,
            "sample_rate": self.sample_rate,
            "last_wav": str(self.last_wav) if self.last_wav else None,
            "out_dir": str(self.out_dir),
        }

    # ------------------------------------------------------------------ intern
    def _write_boot_ping(self, duration_s: float = 0.12) -> Path:
        """A short decaying chirp: audible proof that the card came back up."""
        t = np.linspace(0.0, duration_s, int(self.sample_rate * duration_s), False)
        freq = 880.0 + 40.0 * (self.hits % 8)  # slight pitch shift per restart
        signal = np.sin(2 * np.pi * freq * t) * np.exp(-t * 30.0)
        pcm = (signal * 32767 * 0.6).astype(np.int16)

        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / f"{self.device_name}_restart_{self.hits:04d}.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self.sample_rate)
            wav.writeframes(pcm.tobytes())
        return path

    def __repr__(self) -> str:
        return (
            f"<VirtualSoundCard {self.device_name} state={self.state!r} "
            f"hits={self.hits}>"
        )


if __name__ == "__main__":
    card = VirtualSoundCard()
    for _ in range(3):
        wav_path = card.restart()
        print(f"restarted → {wav_path}")
    print(card.status())
