#!/usr/bin/env python3
"""
Munch robot — robot chef. "GOOD MUNCH TABLE" is the code word.

Each echo cycle tastes the diner (predicted hunger vs. heard craving) and
prints one more row of the GOOD MUNCH TABLE. High surprise → experimental
plate; low surprise → comfort food. The sound card has already restarted
on the hear step before the plate is announced.
"""

from __future__ import annotations

from typing import Any, Dict, List

from kit.chassis import EchoChassis, labeled_mission

# pantry: (dish, course, kcal, tags)
_PANTRY = [
    ("charred citrus greens", "cold", 180, ("bright", "light")),
    ("miso broth with ginger", "hot", 140, ("comfort", "light")),
    ("black-garlic noodles", "hot", 520, ("umami", "hearty")),
    ("smoked paprika lentils", "hot", 410, ("hearty", "earth")),
    ("sesame cucumber coins", "cold", 160, ("bright", "crisp")),
    ("brown-butter squash", "hot", 380, ("comfort", "sweet")),
    ("chili-lime grilled maize", "hot", 290, ("bright", "hearty")),
    ("cocoa-chili mousse", "sweet", 310, ("sweet", "experiment")),
    ("pickled plum granita", "sweet", 120, ("bright", "experiment")),
    ("toasted rice pudding", "sweet", 340, ("comfort", "sweet")),
    ("herb oil flatbread", "share", 260, ("earth", "comfort")),
    ("crispy chickpea scatter", "share", 220, ("crisp", "hearty")),
]


def _pick(cycle: int, surprise: float, d: float, used: set) -> Dict[str, Any]:
    """Score pantry rows against the echo: d shrinks portions, surprise flips style."""
    experimental = surprise >= 0.25
    hearty = d < 1.3  # open space → bigger plate; tight echo → lighter
    best = None
    for i, (dish, course, kcal, tags) in enumerate(_PANTRY):
        if i in used:
            continue
        score = 0.0
        if experimental and "experiment" in tags:
            score += 2.0
        if not experimental and "comfort" in tags:
            score += 2.0
        if hearty and "hearty" in tags:
            score += 1.0
        if not hearty and "light" in tags:
            score += 1.0
        # rotate so later cycles still find a winner
        score += 0.05 * ((cycle + i) % 7)
        if best is None or score > best[0]:
            best = (score, i, dish, course, kcal, tags)
    if best is None:
        i, dish, course, kcal, tags = 0, *_PANTRY[0][0:3], _PANTRY[0][3]
        score = 0.0
    else:
        score, i, dish, course, kcal, tags = best
    portion = round(max(0.55, min(1.15, 1.2 / max(d, 1.0))), 2)
    return {
        "idx": i,
        "dish": dish,
        "course": course,
        "kcal": int(kcal * portion),
        "portion": portion,
        "style": "experimental" if experimental else "comfort",
        "tags": list(tags),
        "score": round(score, 2),
    }


def _table(rows: List[Dict[str, Any]]) -> str:
    headers = ("course", "dish", "kcal", "style", "echo-d")
    body = [
        (
            r["course"],
            r["dish"],
            str(r["kcal"]),
            r["style"],
            f"{r.get('d', 0):.2f}",
        )
        for r in rows
    ]
    widths = [max(len(headers[i]), max((len(row[i]) for row in body), default=0)) for i in range(5)]
    def fmt(row):
        return "| " + " | ".join(row[i].ljust(widths[i]) for i in range(5)) + " |"
    rule = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    lines = ["GOOD MUNCH TABLE", rule, fmt(headers), rule]
    lines.extend(fmt(row) for row in body)
    lines.append(rule)
    return "\n".join(lines)


class MunchRobot(EchoChassis):
    kind = "munch"
    banner = "MUNCH ROBOT  (robot chef)"

    def __init__(self, name: str = "Munch-01", **kwargs):
        kwargs.setdefault(
            "mission",
            labeled_mission("tasting_menu", ["cold", "hot", "share", "sweet"]),
        )
        super().__init__(name, **kwargs)
        self.rows: List[Dict[str, Any]] = []
        self.used: set = set()

    def deliver(self, frame: Dict[str, Any], status: Any) -> Dict[str, Any]:
        surprise = float(frame.get("last_surprise") or 0.0)
        d = float(frame.get("last_d") or 1.0)
        plate = _pick(self.cycle, surprise, d, self.used)
        self.used.add(plate["idx"])
        plate["d"] = round(d, 3)
        plate["surprise"] = surprise
        self.rows.append(plate)
        table = _table(self.rows)
        spoken = f"good munch table {plate['dish']}"
        voice_wav = self.speak(spoken, stem=f"munch_announce_{self.cycle:04d}")
        return {
            "munch": {
                "plate": plate,
                "table": table,
                "code_word": "GOOD MUNCH TABLE",
                "announce": str(voice_wav),
            }
        }

    def render_delivery(self, frame: Dict[str, Any]) -> None:
        m = frame.get("munch") or {}
        print()
        for line in (m.get("table") or "").splitlines():
            print(f"  {line}")
        print(f"  announced     {m.get('announce')}")
