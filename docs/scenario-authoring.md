# Scenario authoring

A case is data. Writing one never requires an engine change.

```
scenarios/<case>/
  case.json          structure, against schema/scenario.schema.json
  locales/fa.json    every player-visible string, by key
  assets/            images, audio, video
```

## Steps
1. Write the bible: truth first, then clues, then the order in which the player meets them. Every clue comes before the puzzle that needs it.
2. List characters, evidence, timeline, chapters, threads and endings with stable ids.
3. Write the nodes and the text.
4. Run the validator until it reports no errors.
5. Play it, then have someone play it who does not know the solution.

## Building blocks
| Node | Purpose |
|---|---|
| `message`, `call` | Someone speaks |
| `choice` | Player replies or picks a question; `once` hides a used option, `when` shows it conditionally |
| `puzzle` | Opens a puzzle; continues when solved |
| `branch` | Picks the next node from conditions |
| `ending` | Ends the case |

| Puzzle | Player does |
|---|---|
| `code` | Enters a code; Persian, Arabic and Latin digits are equal |
| `order` | Orders events |
| `contradiction` | Matches a statement with the evidence that disproves it |
| `image_compare` | Finds the telling region across pictures |
| `accusation` | Files the report; the answers choose the outcome |

Conditions: `all`, `any`, `not`, `flag` with `eq/gte/lte`, `has_evidence`, `puzzle_solved`, `visited`.
Effects: `set_flag`, `add_to_flag`, `add_evidence`, `reveal_timeline`, `unlock_thread`, `enter_chapter`.

## Rules the engine applies
- Effects on a node run each time it is entered; `on_solve` runs once.
- A solved puzzle is not asked again. An accusation can be submitted once.
- A puzzle opens only when its required evidence is collected: every compared item of an `image_compare`, the solution of a `contradiction`. Other candidates may be missing; the player is offered only the collected ones.
- `add_to_flag` may not take a flag beyond +/-9007199254740991; the engine refuses the action and the validator reports `FLAG_OUT_OF_RANGE`.
- JSON files repeat no key and nest at most 64 objects and arrays. Numbers are integers in that same range, written without a fraction or exponent. `packages/engine/test/fixtures/strict_json.json` holds the test cases for both implementations.
- The first matching `branch` case wins.
- A thread must be unlocked before anyone writes in it.
- Evidence text states facts. Conclusions belong to characters and to the player.

## Validator
`python3 tools/validator/validate.py scenarios/<case> [--release] [--json] [--engine 0.1.0]`. Exit code 0 means clean, 1 errors, 2 cannot read the package.

It checks the schema, ids, references, text keys, media paths, reachability, dead ends, conditions that can never be true, evidence missing when a puzzle opens, solutions, endings and version ranges. It walks the real play states, not only the graph, and reports an error rather than passing if it hits its limit.

It cannot judge whether a puzzle is fair, fun or well written. That needs people.

## Draft limits (0.1.0)
- A choice whose options are all hidden has no automatic fallback; the validator reports it.
- Group chats, video calls, timed events and several correct accusations are not in the draft.
- Plurals and gendered text for other languages are not designed yet.
