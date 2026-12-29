# ADR 0002: Public code repository, private future cases

- Status: accepted by the Product Owner, 2026-12-29. Replaces the private-repository requirement in the original brief.

## Decision
- This repository stays public: engine, app, schema, tools, documents and case 1.
- Every later scenario and all paid content are private from their first commit. That covers scripts, bibles, media and solutions.

## Consequences
- The solution of case 1 can be read by anyone. Making the repository private later would not undo that.
- Before case 2 starts, the Product Owner needs to provide a private repository for scenarios. It is a prerequisite of Phase 2.
- Public tests use case 1 and small invented fixtures. The proof that case 2 runs on an unchanged engine runs in the private repository, against a pinned engine commit; only its result is reported here.
- Review requests here must not quote future stories.
- The layout and rules for the private repository are in [private cases](../private-cases.md).
