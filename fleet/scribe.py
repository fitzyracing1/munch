#!/usr/bin/env python3
"""
Scribe robot — reads an AI brief, writes the software itself, and delivers
the result as audio.

The brief is the "AI": a spec plus tests (and, as a fallback, the
predictive-echo skill itself). Candidate programs are the scatterers.
Each cycle:

    predict which program will pass → push that path → do (exec) →
    hear the real test echo → correct the hypothesis

When a candidate passes, it is written to artifacts/code/ and spoken
through the virtual sound card. The sound card has already been restarted
on the hear step of the skill loop before this layer speaks.
"""

from __future__ import annotations

import ast
import re
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from kit.chassis import EchoChassis, labeled_mission
from optimus.paths import ARTIFACTS_DIR, REPO_ROOT, SKILL_ROOT

CODE_DIR = ARTIFACTS_DIR / "code"
BRIEFS_DIR = Path(__file__).resolve().parent / "briefs"


# ---------------------------------------------------------------------------
# Built-in candidate libraries (the scribe's "internal echo hypothesis")
# ---------------------------------------------------------------------------
CANDIDATES: Dict[str, List[Tuple[str, str]]] = {
    "shade_heading": [
        (
            "plus90",
            "def shade_heading(az):\n    return (float(az) + 90.0) % 360.0\n",
        ),
        (
            "identity",
            "def shade_heading(az):\n    return float(az) % 360.0\n",
        ),
        (
            "opposite",
            "def shade_heading(az):\n    return (float(az) + 180.0) % 360.0\n",
        ),
    ],
    "risk_divisor": [
        (
            "flat",
            "def risk_divisor(nearest):\n    return 1.0\n",
        ),
        (
            "over_four",
            "def risk_divisor(nearest):\n"
            "    n = float('inf') if nearest is None else float(nearest)\n"
            "    return 1.0 + max(0.0, 1.0 - n / 4.0)\n",
        ),
        (
            "skill_form",
            "def risk_divisor(nearest):\n"
            "    n = float('inf') if nearest is None else float(nearest)\n"
            "    return 1.0 + max(0.0, 1.0 - n / 2.0)\n",
        ),
    ],
}


def parse_brief(path: Path) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    goal_m = re.search(r"^## Goal\s*$[\s]*^(\S+)", text, re.M)
    goal = goal_m.group(1).strip() if goal_m else path.stem
    tests = []
    in_tests = False
    for line in text.splitlines():
        if line.strip().startswith("## Tests"):
            in_tests = True
            continue
        if in_tests and line.startswith("## "):
            break
        if not in_tests:
            continue
        m = re.match(r"([A-Za-z_]\w*)\((.*)\)\s*==\s*(.+)$", line.strip())
        if not m:
            continue
        name, args_s, exp_s = m.group(1), m.group(2), m.group(3)
        args = ast.literal_eval(f"({args_s},)") if args_s.strip() else tuple()
        if not isinstance(args, tuple):
            args = (args,)
        expected = ast.literal_eval(exp_s)
        tests.append({"fn": name, "args": args, "expected": expected})
    return {"name": goal, "path": path, "text": text, "tests": tests}


def load_briefs() -> List[Dict[str, Any]]:
    briefs = [parse_brief(p) for p in sorted(BRIEFS_DIR.glob("*.md"))]
    if briefs:
        return briefs
    # Fallback: treat the skill itself as the AI source.
    skill = SKILL_ROOT / "SKILL.md"
    return [
        {
            "name": "risk_divisor",
            "path": skill,
            "text": skill.read_text(encoding="utf-8") if skill.exists() else "",
            "tests": [
                {"fn": "risk_divisor", "args": (None,), "expected": 1.0},
                {"fn": "risk_divisor", "args": (2.0,), "expected": 1.0},
                {"fn": "risk_divisor", "args": (0.0,), "expected": 2.0},
            ],
        }
    ]


def _close(a: Any, b: Any) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError):
        return a == b


def hear_tests(source: str, tests: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Run the candidate against the brief's tests — the real echo."""
    ns: Dict[str, Any] = {}
    try:
        exec(source, ns, ns)  # noqa: S102  — candidate is from our own library
    except Exception as exc:
        return {
            "ok": False,
            "passed": 0,
            "failed": len(tests),
            "error": f"exec: {exc}",
            "details": [],
        }
    details = []
    passed = 0
    for t in tests:
        fn = ns.get(t["fn"])
        if not callable(fn):
            details.append({"ok": False, "error": f"missing {t['fn']}"})
            continue
        try:
            got = fn(*t["args"])
            ok = _close(got, t["expected"])
        except Exception as exc:
            got, ok = f"raised {exc}", False
        details.append(
            {
                "ok": ok,
                "call": f"{t['fn']}{t['args']}",
                "expected": t["expected"],
                "got": got,
            }
        )
        if ok:
            passed += 1
    failed = len(tests) - passed
    return {
        "ok": failed == 0 and len(tests) > 0,
        "passed": passed,
        "failed": failed,
        "error": None,
        "details": details,
    }


class CodeHypothesis:
    """Scatterer list whose 'positions' are candidate programs."""

    def __init__(self, names: List[str]):
        self.strength = {n: 0.4 for n in names}

    def predict(self) -> str:
        return max(self.strength, key=self.strength.get)

    def correct(self, name: str, passed: bool, surprise: float) -> None:
        if passed:
            self.strength[name] = min(1.0, self.strength[name] + 0.45)
        else:
            self.strength[name] *= 0.45
            # leftover surprise leaks onto the next-best untried
            rest = [k for k in self.strength if k != name]
            if rest:
                bump = rest[int(surprise * 10) % len(rest)]
                self.strength[bump] = min(1.0, self.strength[bump] + 0.2)


class ScribeRobot(EchoChassis):
    kind = "scribe"
    banner = "SCRIBE ROBOT  (reads AI · writes software · speaks it)"

    def __init__(self, name: str = "Scribe-01", **kwargs):
        self.briefs = load_briefs()
        labels = [b["name"] for b in self.briefs]
        kwargs.setdefault("mission", labeled_mission("ai_briefs", labels, spacing=1.6))
        super().__init__(name, **kwargs)
        self.hypotheses = {
            b["name"]: CodeHypothesis([c[0] for c in CANDIDATES.get(b["name"], [])])
            for b in self.briefs
        }
        self.written: Dict[str, Path] = {}
        self.last_ok: Dict[str, bool] = {}
        CODE_DIR.mkdir(parents=True, exist_ok=True)

    def _brief_for_cycle(self) -> Dict[str, Any]:
        if not self.briefs:
            raise RuntimeError("no AI briefs to read")
        # stay on a brief until it passes, then advance
        for b in self.briefs:
            if not self.last_ok.get(b["name"]):
                return b
        return self.briefs[min(self.cycle - 1, len(self.briefs) - 1)]

    def deliver(self, frame: Dict[str, Any], status: Any) -> Dict[str, Any]:
        brief = self._brief_for_cycle()
        cands = CANDIDATES.get(brief["name"], [])
        if not cands:
            spoken = f"scribe failed {brief['name']} no candidates"
            wav = self.speak(spoken, stem=f"scribe_{self.cycle:04d}")
            return {"scribe": {"ok": False, "error": "no candidates", "announce": str(wav)}}

        hypo = self.hypotheses[brief["name"]]
        pick_name = hypo.predict()
        pick_src = dict(cands)[pick_name]

        # predicted echo: the hypothesis believes this candidate will pass
        predicted_ok = hypo.strength[pick_name] >= 0.7
        heard = hear_tests(pick_src, brief["tests"])
        surprise = 0.0 if heard["ok"] == predicted_ok else 0.6 + 0.1 * heard["failed"]
        hypo.correct(pick_name, heard["ok"], surprise)

        out_path: Optional[Path] = None
        if heard["ok"]:
            out_path = CODE_DIR / f"{brief['name']}.py"
            header = (
                f'"""\nAuto-written by {self.name} from AI brief {brief["path"].name}.\n'
                f"Predictive-echo candidate: {pick_name}\n"
                f'"""\n\n'
            )
            out_path.write_text(header + pick_src, encoding="utf-8")
            self.written[brief["name"]] = out_path
            self.last_ok[brief["name"]] = True
            spoken = (
                f"wrote {brief['name'].replace('_', ' ')}. "
                f"{heard['passed']} tests passed. file ready."
            )
        else:
            spoken = (
                f"scribe {brief['name'].replace('_', ' ')} "
                f"{heard['passed']} passed {heard['failed']} failed. correcting."
            )
        wav = self.speak(spoken, stem=f"scribe_{brief['name']}_{self.cycle:04d}")
        return {
            "scribe": {
                "brief": brief["name"],
                "brief_path": str(brief["path"]),
                "candidate": pick_name,
                "predicted_ok": predicted_ok,
                "heard": {
                    "ok": heard["ok"],
                    "passed": heard["passed"],
                    "failed": heard["failed"],
                    "details": heard["details"],
                    "error": heard["error"],
                },
                "surprise": round(surprise, 3),
                "strengths": dict(hypo.strength),
                "written": str(out_path) if out_path else None,
                "announce": str(wav),
                "source": pick_src if heard["ok"] else None,
            }
        }

    def render_delivery(self, frame: Dict[str, Any]) -> None:
        s = frame.get("scribe") or {}
        heard = s.get("heard") or {}
        mark = "PASS" if heard.get("ok") else "FAIL"
        print(f"  brief         {s.get('brief')}  (read {Path(s.get('brief_path') or '').name})")
        print(f"  predicted     candidate={s.get('candidate')}  expect_pass={s.get('predicted_ok')}")
        print(f"  heard tests   {mark}  {heard.get('passed')} passed / {heard.get('failed')} failed")
        print(f"  hypothesis    {s.get('strengths')}")
        if s.get("written"):
            print(f"  wrote         {s['written']}")
            src = s.get("source") or ""
            for line in src.rstrip().splitlines():
                print(f"                {line}")
        print(f"  audio         {Path(s['announce']).name if s.get('announce') else '—'}  “{self.voice.transcript[-1] if self.voice.transcript else ''}”")
