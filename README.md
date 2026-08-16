# axb-optimus

Repository for the **Optimus-class humanoid** built around the `axb-predictive-echo` skill.

## Contents

- `skill/` — the axb-predictive-echo skill: `SKILL.md` plus the reference
  implementations `scripts/axb_robot.py` and `scripts/axb_predictive_echo.py`
  (read-only, never modified by the Optimus layer)
- `optimus/` — full OptimusClass (body, sensors, mission, telemetry, restart)
- `sim/` — virtual sound card
- `robot.py` — thin wrapper / entry point

## Core rule (Optimus layer)

**Every time the cycle hits echo → restart the virtual sound card.**

Concretely:

- `OptimusEars.listen()` restarts the card before every real-echo acquisition,
  so each predict → decide → push → do → **hear** → correct cycle produces
  exactly one sound-card restart (and one boot-ping WAV in `artifacts/audio/`).
- `OptimusClass.wait_and_see()` restarts the card on the HEAR step of the
  language cycle.
- `OptimusClass.restart()` also always restarts the sound card first.

Skill invariants remain untouched — the rule lives entirely in the Optimus layer.

## Quick start

```bash
pip install -r requirements.txt

python robot.py                # patrol demo (14 cycles max)
python robot.py --cycles 6     # shorter run
python robot.py --wait "topic" # one wait-and-see ping
```

Or from Python:

```python
from optimus.core import OptimusClass

bot = OptimusClass(name="Optimus-01")
bot.run(max_cycles=10)
bot.restart()
bot.summary()
```

Bare skill demos (no Optimus layer, no sound card):

```bash
python skill/scripts/axb_predictive_echo.py   # pure control loop
python skill/scripts/axb_robot.py             # full robot + wait-and-see
python skill/scripts/axb_robot.py --wait      # interactive topic observer
```

## Paths

Artifacts (boot-ping WAVs, telemetry JSONL) go to `artifacts/` inside the repo.
Override with environment variables:

- `AXB_SKILL_ROOT` — use a skill checkout outside this repo
- `AXB_ARTIFACTS_DIR` — redirect audio + telemetry output
