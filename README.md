# game-1

A Persian detective game platform: one scenario-driven engine, many original cases. Working title: «آخرین بازدید».

**Status: Phase 0, product definition.** There is no app yet. What runs today is the draft scenario validator and the first case as data.

> The first case's bible and package contain the full solution.

## Start here
| Document | What it decides |
|---|---|
| [Product brief](docs/product-brief.md) | Players, experience, business model, limits |
| [ADR 0001](docs/adr/0001-client-technology.md) | Flutter, with a pure Dart engine |
| [ADR 0002](docs/adr/0002-public-repository.md) | Public code, private future cases |
| [Architecture](docs/architecture.md) | Layers, engine contract, saves, purchases, repository structure |
| [Scenario authoring](docs/scenario-authoring.md) | How a case is written and checked |
| [First case](docs/narrative/case-01-bible.md) | Story, clues, puzzles, endings (spoilers) |
| [Visual direction](docs/design/visual-direction.md) | Title, type, colour, five prototype screens |
| [Roadmap and backlog](docs/roadmap.md) | Milestones, acceptance criteria, costs |
| [Test strategy](docs/testing/strategy.md) | What is tested, by whom |
| [Privacy and risks](docs/privacy-and-risks.md) | Data, permissions, open risks |

## Run the checks
Python 3.11 or newer.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r tools/validator/requirements.txt
python -m unittest discover -s tools/validator/tests
python tools/validator/validate.py scenarios/nilan-folio
```

`--release` also rejects media files that are still planned. The first case fails `--release` on purpose until its nine media files exist.

No license is granted; all rights reserved.
