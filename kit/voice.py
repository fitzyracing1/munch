#!/usr/bin/env python3
"""
Formant robot voice.

No external TTS — a small phoneme table + grapheme rules render short
English phrases to PCM so every specialist can deliver results as audio
through the virtual sound card.
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

import numpy as np

# (F1, F2, F3, voiced) — Hz. Unvoiced phonemes use noise through the same formants.
_PHONEMES: Dict[str, Tuple[float, float, float, bool]] = {
    "IY": (270, 2290, 3010, True),
    "IH": (390, 1990, 2550, True),
    "EY": (530, 1840, 2480, True),
    "EH": (530, 1840, 2480, True),
    "AE": (660, 1720, 2410, True),
    "AA": (730, 1090, 2440, True),
    "AH": (640, 1190, 2390, True),
    "AO": (570, 840, 2410, True),
    "OW": (570, 840, 2410, True),
    "UH": (440, 1020, 2240, True),
    "UW": (300, 870, 2240, True),
    "ER": (490, 1350, 1690, True),
    "AX": (500, 1500, 2500, True),
    "P": (400, 1100, 2300, False),
    "B": (400, 1100, 2300, True),
    "T": (400, 1800, 2600, False),
    "D": (400, 1700, 2500, True),
    "K": (400, 2000, 2800, False),
    "G": (400, 1900, 2600, True),
    "F": (400, 1400, 2500, False),
    "V": (400, 1400, 2500, True),
    "S": (400, 1800, 3200, False),
    "Z": (400, 1800, 3200, True),
    "SH": (400, 1800, 2500, False),
    "ZH": (400, 1800, 2500, True),
    "TH": (400, 1600, 2500, False),
    "DH": (400, 1400, 2500, True),
    "M": (300, 1200, 2200, True),
    "N": (300, 1400, 2500, True),
    "NG": (300, 1100, 2300, True),
    "L": (400, 1200, 2600, True),
    "R": (400, 1100, 1600, True),
    "W": (300, 700, 2200, True),
    "Y": (300, 2200, 3000, True),
    "HH": (400, 1800, 2600, False),
    "CH": (400, 1800, 2600, False),
    "JH": (400, 1800, 2600, True),
    "SP": (0, 0, 0, False),
}

# Hand-tuned lexicon for the phrases these robots actually speak.
_LEXICON: Dict[str, str] = {
    "a": "AX",
    "and": "AE N D",
    "audio": "AO D IY OW",
    "bar": "B AA R",
    "bravo": "B R AA V OW",
    "card": "K AA R D",
    "charlie": "CH AA R L IY",
    "chef": "SH EH F",
    "code": "K OW D",
    "commit": "K AX M IH T",
    "committed": "K AX M IH T IH D",
    "course": "K AO R S",
    "cycle": "S AY K AX L",
    "demand": "D IH M AE N D",
    "draft": "D R AE F T",
    "delivered": "D IH L IH V ER D",
    "direction": "D ER EH K SH AX N",
    "east": "IY S T",
    "echo": "EH K OW",
    "eight": "EY T",
    "failed": "F EY L D",
    "file": "F AY L",
    "five": "F AY V",
    "four": "F AO R",
    "goal": "G OW L",
    "goals": "G OW L Z",
    "good": "G UH D",
    "heading": "HH EH D IH NG",
    "high": "HH AY",
    "lick": "L IH K",
    "minor": "M AY N ER",
    "much": "M AH CH",
    "munch": "M AH N CH",
    "nine": "N AY N",
    "north": "N AO R TH",
    "of": "AH V",
    "one": "W AH N",
    "passed": "P AE S T",
    "pentatonic": "P EH N T AX T AA N IH K",
    "point": "P OY N T",
    "refine": "R IH F AY N",
    "ready": "R EH D IY",
    "restart": "R IY S T AA R T",
    "riff": "R IH F",
    "safe": "S EY F",
    "scribe": "S K R AY B",
    "seek": "S IY K",
    "served": "S ER V D",
    "seven": "S EH V AX N",
    "shade": "SH EY D",
    "six": "S IH K S",
    "software": "S AO F T W EH R",
    "sound": "S AW N D",
    "south": "S AW TH",
    "sun": "S AH N",
    "table": "T EY B AX L",
    "tests": "T EH S T S",
    "three": "TH R IY",
    "too": "T UW",
    "two": "T UW",
    "ultraviolet": "AH L T R AX V AY AX L EH T",
    "warning": "W AO R N IH NG",
    "west": "W EH S T",
    "wrote": "R OW T",
    "zero": "Z IY R OW",
    "ay": "EY",
}

# Extra diphthongs used by the lexicon (approximated as two vowels).
_PHONEMES["AY"] = (730, 1090, 2440, True)
_PHONEMES["AW"] = (730, 1090, 2440, True)
_PHONEMES["OY"] = (570, 840, 2410, True)


def _g2p_word(word: str) -> List[str]:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return []
    if w in _LEXICON:
        return _LEXICON[w].split()
    # very small letter-to-sound fallback
    out: List[str] = []
    i = 0
    while i < len(w):
        pair = w[i : i + 2]
        if pair in ("th",):
            out.append("TH")
            i += 2
        elif pair in ("sh", "ch"):
            out.append(pair.upper())
            i += 2
        elif pair == "ng":
            out.append("NG")
            i += 2
        elif pair == "oo":
            out.append("UW")
            i += 2
        elif pair == "ee":
            out.append("IY")
            i += 2
        else:
            ch = w[i]
            out.append(
                {
                    "a": "AE",
                    "e": "EH",
                    "i": "IH",
                    "o": "AA",
                    "u": "AH",
                    "y": "IY",
                    "b": "B",
                    "c": "K",
                    "d": "D",
                    "f": "F",
                    "g": "G",
                    "h": "HH",
                    "j": "JH",
                    "k": "K",
                    "l": "L",
                    "m": "M",
                    "n": "N",
                    "p": "P",
                    "q": "K",
                    "r": "R",
                    "s": "S",
                    "t": "T",
                    "v": "V",
                    "w": "W",
                    "x": "K",
                    "z": "Z",
                }.get(ch, "AX")
            )
            i += 1
    return out


def tokenize(text: str) -> List[str]:
    """Split text into speakable tokens; digits become words."""
    digits = {
        "0": "zero",
        "1": "one",
        "2": "two",
        "3": "three",
        "4": "four",
        "5": "five",
        "6": "six",
        "7": "seven",
        "8": "eight",
        "9": "nine",
    }
    raw = re.findall(r"[A-Za-z]+|\d+", text)
    tokens: List[str] = []
    for tok in raw:
        if tok.isdigit():
            tokens.extend(digits[d] for d in tok)
        else:
            tokens.append(tok.lower())
    return tokens


def _synth_phone(phone: str, sr: int, f0: float, rng: np.random.Generator) -> np.ndarray:
    if phone == "SP":
        return np.zeros(int(sr * 0.08))
    spec = _PHONEMES.get(phone, (500, 1500, 2500, True))
    f1, f2, f3, voiced = spec
    dur = 0.055 if not voiced else 0.085
    n = max(1, int(sr * dur))
    t = np.arange(n) / sr
    if voiced:
        # band-limited glottal buzz through three formant sines
        buzz = np.sin(2 * np.pi * f0 * t)
        buzz += 0.35 * np.sin(2 * np.pi * 2 * f0 * t)
        sig = (
            0.55 * np.sin(2 * np.pi * f1 * t)
            + 0.30 * np.sin(2 * np.pi * f2 * t)
            + 0.12 * np.sin(2 * np.pi * f3 * t)
        ) * (0.55 + 0.45 * buzz)
    else:
        noise = rng.normal(0.0, 0.35, n)
        sig = noise * (
            0.4 * np.sin(2 * np.pi * max(f1, 200) * t)
            + 0.4 * np.sin(2 * np.pi * max(f2, 400) * t)
        )
    # short attack / release so phones don't click
    fade = min(40, n // 4)
    env = np.ones(n)
    env[:fade] = np.linspace(0.0, 1.0, fade)
    env[-fade:] = np.linspace(1.0, 0.0, fade)
    return (sig * env).astype(float)


def speak_pcm(text: str, sample_rate: int = 16_000, f0: float = 108.0) -> np.ndarray:
    """Render `text` to a mono float PCM buffer in [-1, 1]."""
    rng = np.random.default_rng(7)
    phones: List[str] = []
    for tok in tokenize(text):
        phones.extend(_g2p_word(tok))
        phones.append("SP")
    chunks = [_synth_phone(p, sample_rate, f0, rng) for p in phones] or [np.zeros(1)]
    pcm = np.concatenate(chunks)
    peak = float(np.max(np.abs(pcm))) or 1.0
    return (pcm / peak * 0.85).astype(float)


class Voice:
    """Stateful speaker that keeps a transcript of everything it said."""

    def __init__(self, sample_rate: int = 16_000, f0: float = 108.0):
        self.sample_rate = sample_rate
        self.f0 = f0
        self.transcript: List[str] = []

    def render(self, text: str) -> np.ndarray:
        self.transcript.append(text)
        return speak_pcm(text, self.sample_rate, self.f0)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    phrase = " ".join(sys.argv[1:]) or "seek shade heading one eight zero"
    pcm = speak_pcm(phrase)
    out = Path("artifacts/audio/voice_demo.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    import wave

    with wave.open(str(out), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16_000)
        wav.writeframes((pcm * 32767).astype(np.int16).tobytes())
    print(f"spoke {phrase!r} → {out} ({len(pcm)/16000:.2f}s)")
