# Working rules

- Read `docs/architecture.md` and the ADRs before changing structure. Read only the files a task needs.
- Manager: Claude Opus 5.6. Implementation, content and tests: the agents in `.claude/agents/` (Claude Sonnet 5.6).
- No direct changes to `main`. One feature branch and one focused pull request per task.
- The engine holds no story: no case ids, character names or story text in engine or app code. Interface labels are allowed in the app.
- Player-visible case text lives in `scenarios/<case>/locales/`. Published ids are never renamed or reused.
- This repository is public. Never commit secrets, signing keys, personal data, or any case other than case 1 (ADR 0002).
- No real payments, paid services or store publication without the Product Owner's approval.
- Before a pull request: `python3 -m unittest discover -s tools/validator/tests` and validate every case.
- Report planned work, local tests, CI and real-device checks separately. Dot reviews an exact commit; a new commit needs a new review.
