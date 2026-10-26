# axb-optimus

Repository for the **Optimus-class** robots built around the `axb-predictive-echo` skill.

Every specialist shares the same chassis: the skill is never modified, and
**every time the cycle hits echo the virtual sound card is restarted**.

## Robots

| command | robot | what it delivers |
|---|---|---|
| `python robot.py` / `patrol` | OptimusClass | perimeter patrol (original humanoid) |
| `python robot.py riff` | RiffRobot | a guitar lick after every echo, plus a spoken announce |
| `python robot.py sun` | SunRobot | hourly sun/UV data, dose tracker, shade heading when you're getting too much sun |
| `python robot.py munch` | MunchRobot | **GOOD MUNCH TABLE** — code word for the robot chef |
| `python robot.py scribe` | ScribeRobot | reads an AI brief, writes the software itself, speaks the result |
| `python robot.py goals` | GoalsRobot | writes, splits, and commits goals; pushes the written target into the mission |
| `python robot.py fleet` | all specialists | back-to-back demo |

## Core rule (Optimus layer)

**Every time the cycle hits echo → restart the virtual sound card.**

- `OptimusEars.listen()` restarts the card before every real-echo acquisition.
- `wait_and_see()` restarts the card on the HEAR step of the language cycle.
- `restart()` always restarts the sound card first.

Payload audio (riffs, spoken advice, chef announce, scribe results) is
written with `VirtualSoundCard.emit()` and does **not** bump the hit
counter — only echo-hit `restart()` does.

## Quick start

```bash
pip install -r requirements.txt

python robot.py riff
python robot.py sun
python robot.py sun --live          # Open-Meteo UV if the network allows
python robot.py munch               # prints a GOOD MUNCH TABLE
python robot.py scribe              # writes artifacts/code/*.py and speaks it
python robot.py goals               # writes artifacts/goals/GOALS.md
python robot.py fleet
python robot.py --wait "any topic"
```

## Layout

- `skill/` — axb-predictive-echo skill (read-only)
- `sim/virtual_sound_card.py` — virtual sound card (`restart` + `emit`)
- `kit/` — shared EchoChassis + formant robot voice
- `optimus/` — original patrol humanoid
- `fleet/` — riff, sun, munch, scribe, goals
- `fleet/briefs/` — AI specs the scribe reads and implements
- `robot.py` — dispatcher

## Scribe

The scribe treats a markdown brief as the AI source (goal + spec + tests).
Candidate programs are the echo hypothesis. Each cycle predicts which
candidate will pass, executes it, hears the real test results, and
corrects. The first passing program is written to `artifacts/code/` and
delivered as audio (`artifacts/audio/scribe/*.wav` + a `.txt` transcript).

Default briefs: `shade_heading` (walk away from the sun) and
`risk_divisor` (the skill's `d = 1 + max(0, 1 - nearest/2)` equation).

## Goals

The goals robot's only extra belief is a written goal board. Each echo
cycle predicts the next write (`draft` / `split` / `refine` / `commit`),
hears real progress, and corrects. High surprise splits a far goal into a
nearer mark; a stable echo commits. The committed target is pushed onto
the live mission so the chassis drives toward what was written.

Board: `artifacts/goals/GOALS.md` plus one `goal_NNNN.md` per cycle.

## Paths

Artifacts go to `artifacts/` inside the repo (`audio/`, `logs/`, `code/`, `goals/`).
Override with `AXB_SKILL_ROOT` / `AXB_ARTIFACTS_DIR`.

## Plans

This project is free, and its license stays as is. Support it through [GitHub Sponsors](https://github.com/sponsors/fitzyracing1):

- **Free**: use the code, community support.
- **Pro ($49/month)**: priority issues and support.
- **Team ($199/month)**: priority support for your team plus early access.
