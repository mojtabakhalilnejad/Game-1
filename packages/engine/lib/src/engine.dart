import 'actions.dart';
import 'code_normalisation.dart';
import 'events.dart';
import 'integrity.dart';
import 'limits.dart';
import 'scenario.dart';
import 'scenario_exception.dart';
import 'state.dart';

/// Nodes one action may pass through. Only branches and already solved
/// puzzles advance by themselves, so reaching this means a loop.
const maxAutomaticSteps = 1000;

/// Why an action was refused.
enum Rejection {
  /// The state belongs to another case or does not fit this package.
  incompatibleState,
  storyEnded,

  /// The evidence is a candidate of this puzzle but not collected yet.
  evidenceNotCollected,

  /// This kind of action does not fit the current node or puzzle.
  wrongAction,
  unknownOption,

  /// Hidden by its condition, or a `once` option already used.
  optionNotAvailable,

  /// The answer is not made of the things the puzzle offers, or a code is
  /// longer than [maxCodeAnswerLength].
  invalidAnswer,

  /// Every hint of this puzzle is already revealed.
  noMoreHints,

  /// The playthrough holds as many actions as a save may. Only `Playthrough`
  /// refuses with this.
  historyFull,

  // The rest mean the package has an authoring error on this route.
  accusationAlreadySubmitted,
  threadLocked,
  automaticChainTooLong,

  /// A puzzle would open without the evidence it needs.
  puzzleEvidenceMissing,

  /// `add_to_flag` would take a flag beyond [maxSafeInteger].
  flagOutOfRange,
}

/// The result of an action. If [rejection] is set, [state] is the unchanged
/// input and [events] is empty.
class StepResult {
  StepResult._(this.state, List<GameEvent> events, this.rejection)
    : events = List.unmodifiable(events);

  /// Nothing happened, for [rejection].
  StepResult.refused(GameState state, Rejection rejection)
    : this._(state, const [], rejection);

  final GameState state;
  final List<GameEvent> events;
  final Rejection? rejection;
}

/// Plays one [Scenario]. Holds no playthrough state of its own.
class Engine {
  /// Throws [ScenarioException] if the package cannot even be started.
  Engine(this.scenario) {
    final info = scenario.info;
    final draft = _Draft(
      scenario,
      GameState(
        caseId: info.id,
        caseVersion: info.version,
        nodeId: info.startNode,
        chapterId: info.startChapter,
        flags: scenario.flags,
        evidence: const [],
        timeline: const [],
        unlockedThreads: [
          for (final thread in scenario.threads.values)
            if (thread.initiallyUnlocked) thread.id,
        ],
        visited: const [],
        usedOptions: const [],
        solvedPuzzles: const [],
        hintsUsed: const {},
        actionCount: 0,
      ),
    );
    draft.events.add(ChapterEntered(info.startChapter));
    try {
      draft.enter(info.startNode);
    } on _Refused catch (refused) {
      throw ScenarioException(
        ScenarioError.cannotStart,
        'case.start_node',
        refused.rejection.name,
      );
    }
    _start = StepResult._(draft.build(0), draft.events, null);
  }

  final Scenario scenario;
  late final StepResult _start;

  /// A new playthrough, with the events of its opening.
  StepResult start() => _start;

  /// Applies [action] to [state]. Never throws for a bad action.
  StepResult reduce(GameState state, GameAction action) {
    try {
      if (!_fits(state)) throw const _Refused(Rejection.incompatibleState);
      final draft = _Draft(scenario, state);
      _apply(draft, scenario.nodes[state.nodeId]!, action);
      return StepResult._(
        draft.build(state.actionCount + 1),
        draft.events,
        null,
      );
    } on _Refused catch (refused) {
      return StepResult._(state, const [], refused.rejection);
    }
  }

  /// The options choosable now; empty unless the player is on a choice.
  List<ChoiceOption> availableOptions(GameState state) {
    final node = scenario.nodes[state.nodeId];
    return _fits(state) && node is ChoiceNode
        ? List.unmodifiable(_Draft(scenario, state).available(node))
        : const [];
  }

  /// The text keys of the hints revealed so far for [puzzleId], in order.
  /// Empty for an unknown puzzle or a state that does not fit.
  List<String> revealedHints(GameState state, String puzzleId) {
    final puzzle = scenario.puzzles[puzzleId];
    return puzzle != null && _fits(state)
        ? List.unmodifiable(puzzle.hints.take(state.hintsUsed[puzzleId] ?? 0))
        : const [];
  }

  /// The evidence the player can submit now: the collected candidates of the
  /// open contradiction puzzle. Empty anywhere else. Show only these.
  List<String> availableEvidence(GameState state) {
    if (!_fits(state)) return const [];
    final node = scenario.nodes[state.nodeId];
    if (node is! PuzzleNode || state.solvedPuzzles.contains(node.puzzle)) {
      return const [];
    }
    final puzzle = scenario.puzzles[node.puzzle];
    if (puzzle is! ContradictionPuzzle ||
        !state.evidence.contains(puzzle.solution)) {
      return const [];
    }
    return List.unmodifiable(puzzle.candidates.where(state.evidence.contains));
  }

  bool _fits(GameState state) => checkState(state, scenario) == null;

  void _apply(_Draft draft, Node node, GameAction action) {
    switch (node) {
      case MessageNode(:final next) || CallNode(:final next):
        if (action is! Continue) throw const _Refused(Rejection.wrongAction);
        draft.enter(next);
      case ChoiceNode():
        if (action is! ChooseOption) {
          throw const _Refused(Rejection.wrongAction);
        }
        _choose(draft, node, action.optionId);
      case PuzzleNode():
        _answer(draft, node, action);
      case EndingNode():
        throw const _Refused(Rejection.storyEnded);
      case BranchNode():
        // A play state never rests on a branch.
        throw const _Refused(Rejection.incompatibleState);
    }
  }

  void _choose(_Draft draft, ChoiceNode node, String optionId) {
    final option = node.options.where((o) => o.id == optionId).firstOrNull;
    if (option == null) throw const _Refused(Rejection.unknownOption);
    if (!draft.available(node).contains(option)) {
      throw const _Refused(Rejection.optionNotAvailable);
    }
    if (option.once) draft.usedOptions.add('${node.id}/${option.id}');
    option.effects.forEach(draft.apply);
    draft.enter(option.next);
  }

  void _answer(_Draft draft, PuzzleNode node, GameAction action) {
    final puzzle = scenario.puzzles[node.puzzle]!;
    if (draft.solvedPuzzles.contains(puzzle.id)) {
      throw _Refused(
        puzzle is AccusationPuzzle
            ? Rejection.accusationAlreadySubmitted
            : Rejection.incompatibleState,
      );
    }

    // Before anything else, hints too: only a puzzle that could open counts.
    draft.requireEvidence(puzzle);

    if (action is RequestHint) {
      _revealHint(draft, puzzle);
      return;
    }

    void require(bool offered) {
      if (!offered) throw const _Refused(Rejection.invalidAnswer);
    }

    final String? next;
    switch ((puzzle, action)) {
      case (final CodePuzzle p, SubmitCode(:final text)):
        require(text.runes.length <= maxCodeAnswerLength);
        String normal(String s) => normalizeCode(s, digits: p.normalizeDigits);
        next = p.solutions.map(normal).contains(normal(text))
            ? node.next
            : null;
      case (final OrderPuzzle p, SubmitOrder(:final itemIds)):
        require(
          itemIds.length == p.items.length &&
              p.items.every((item) => itemIds.contains(item.id)),
        );
        next =
            Iterable<int>.generate(itemIds.length)
                .every((i) => itemIds[i] == p.solution[i])
            ? node.next
            : null;
      case (final ContradictionPuzzle p, SubmitEvidence(:final evidenceId)):
        require(p.candidates.contains(evidenceId));
        if (!draft.evidence.contains(evidenceId)) {
          throw const _Refused(Rejection.evidenceNotCollected);
        }
        next = evidenceId == p.solution ? node.next : null;
      case (final ImageComparePuzzle p, SubmitRegion(:final regionId)):
        require(p.regions.any((r) => r.id == regionId));
        next = regionId == p.solution ? node.next : null;
      case (final AccusationPuzzle p, SubmitAccusation(:final answers)):
        // Submitted only once, so an incomplete report is refused.
        require(
          answers.length == p.fields.length &&
              p.fields.every(
                (f) => f.options.any((o) => o.id == answers[f.id]),
              ),
        );
        final correct = {
          for (final f in p.fields)
            if (answers[f.id] == f.solution) f.id,
        };
        next = p.outcomes
            .firstWhere((o) => o.requiresCorrect.every(correct.contains))
            .next;
      case (CodePuzzle(), _) ||
          (OrderPuzzle(), _) ||
          (ContradictionPuzzle(), _) ||
          (ImageComparePuzzle(), _) ||
          (AccusationPuzzle(), _):
        throw const _Refused(Rejection.wrongAction);
    }

    if (next == null) {
      draft.events.add(AnswerIncorrect(puzzle.id));
      return;
    }
    draft.solvedPuzzles.add(puzzle.id);
    draft.events.add(PuzzleSolved(puzzle.id));
    puzzle.onSolve.forEach(draft.apply);
    draft.enter(next);
  }

  /// Changes nothing that a condition can read.
  void _revealHint(_Draft draft, Puzzle puzzle) {
    final used = draft.hintsUsed[puzzle.id] ?? 0;
    if (used >= puzzle.hints.length) {
      throw const _Refused(Rejection.noMoreHints);
    }
    draft.hintsUsed[puzzle.id] = used + 1;
    draft.events.add(HintRevealed(puzzle.id, used + 1, puzzle.hints[used]));
  }
}

class _Refused implements Exception {
  const _Refused(this.rejection);
  final Rejection rejection;
}

/// A mutable copy of a state while one action runs. Thrown away on refusal.
class _Draft {
  _Draft(this.scenario, this.from)
    : nodeId = from.nodeId,
      chapterId = from.chapterId,
      flags = Map.of(from.flags),
      evidence = from.evidence.toList(),
      timeline = from.timeline.toList(),
      threads = from.unlockedThreads.toList(),
      visited = from.visited.toList(),
      usedOptions = from.usedOptions.toList(),
      solvedPuzzles = from.solvedPuzzles.toList(),
      hintsUsed = Map.of(from.hintsUsed);

  final Scenario scenario;
  final GameState from;
  final List<GameEvent> events = [];
  String nodeId;
  String chapterId;
  final Map<String, Object> flags;
  final List<String> evidence;
  final List<String> timeline;
  final List<String> threads;
  final List<String> visited;
  final List<String> usedOptions;
  final List<String> solvedPuzzles;
  final Map<String, int> hintsUsed;

  GameState build(int actionCount) => GameState(
    caseId: from.caseId,
    caseVersion: from.caseVersion,
    nodeId: nodeId,
    chapterId: chapterId,
    flags: flags,
    evidence: evidence,
    timeline: timeline,
    unlockedThreads: threads,
    visited: visited,
    usedOptions: usedOptions,
    solvedPuzzles: solvedPuzzles,
    hintsUsed: hintsUsed,
    actionCount: actionCount,
  );

  /// Enters [id] and keeps going until the player has something to do.
  void enter(String id) {
    var target = id;
    for (var step = 0; step < maxAutomaticSteps; step++) {
      final node = scenario.nodes[target]!;
      nodeId = node.id;
      if (!visited.contains(node.id)) visited.add(node.id);
      node.effects.forEach(apply);
      switch (node) {
        case MessageNode():
          _requireOpen(node.thread);
          events.add(
            MessageShown(
              nodeId: node.id,
              threadId: node.thread,
              from: node.from,
              textKey: node.textKey,
              assetId: node.asset,
            ),
          );
          return;
        case CallNode():
          events.add(
            CallReceived(
              nodeId: node.id,
              from: node.from,
              transcriptKey: node.transcriptKey,
              assetId: node.asset,
            ),
          );
          return;
        case ChoiceNode():
          _requireOpen(node.thread);
          events.add(
            ChoiceOffered(node.id, node.thread, [
              for (final option in available(node)) option.id,
            ]),
          );
          return;
        case PuzzleNode():
          if (!solvedPuzzles.contains(node.puzzle)) {
            requireEvidence(scenario.puzzles[node.puzzle]!);
            events.add(PuzzleOpened(node.id, node.puzzle));
            return;
          }
          // Only an accusation has no 'next' (checked when loading).
          target =
              node.next ??
              (throw const _Refused(Rejection.accusationAlreadySubmitted));
        case BranchNode():
          target =
              node.cases.where((c) => holds(c.when)).firstOrNull?.next ??
              node.otherwise;
        case EndingNode():
          events.add(EndingReached(node.id, node.ending));
          return;
      }
    }
    throw const _Refused(Rejection.automaticChainTooLong);
  }

  void _requireOpen(String thread) {
    if (!threads.contains(thread)) {
      throw const _Refused(Rejection.threadLocked);
    }
  }

  /// The same requirement as the validator's `PUZZLE_EVIDENCE_MISSING`.
  void requireEvidence(Puzzle puzzle) {
    final needed = switch (puzzle) {
      ImageComparePuzzle(evidence: final compared) => compared,
      ContradictionPuzzle(:final solution) => [solution],
      CodePuzzle() || OrderPuzzle() || AccusationPuzzle() => const <String>[],
    };
    if (!needed.every(evidence.contains)) {
      throw const _Refused(Rejection.puzzleEvidenceMissing);
    }
  }

  List<ChoiceOption> available(ChoiceNode node) => [
    for (final option in node.options)
      if (!usedOptions.contains('${node.id}/${option.id}') &&
          (option.when == null || holds(option.when!)))
        option,
  ];

  bool holds(Condition condition) => switch (condition) {
    AllOf(:final conditions) => conditions.every(holds),
    AnyOf(:final conditions) => conditions.any(holds),
    Not(condition: final inner) => !holds(inner),
    FlagIs(:final flag, :final op, :final value) => switch (op) {
      FlagOp.eq => flags[flag] == value,
      FlagOp.gte => (flags[flag]! as int) >= (value as int),
      FlagOp.lte => (flags[flag]! as int) <= (value as int),
    },
    HasEvidence(evidence: final id) => evidence.contains(id),
    PuzzleIsSolved(:final puzzle) => solvedPuzzles.contains(puzzle),
    Visited(:final node) => visited.contains(node),
  };

  void apply(Effect effect) {
    void addNew(List<String> list, String id, GameEvent event) {
      if (list.contains(id)) return;
      list.add(id);
      events.add(event);
    }

    switch (effect) {
      case SetFlag(:final flag, :final value):
        flags[flag] = value;
      case AddToFlag(:final flag, :final by):
        final sum = (flags[flag]! as int) + by;
        if (!isSafeInteger(sum)) {
          throw const _Refused(Rejection.flagOutOfRange);
        }
        flags[flag] = sum;
      case AddEvidence(evidence: final id):
        addNew(evidence, id, EvidenceAdded(id));
      case RevealTimeline(:final entry):
        addNew(timeline, entry, TimelineRevealed(entry));
      case UnlockThread(:final thread):
        addNew(threads, thread, ThreadUnlocked(thread));
      case EnterChapter(:final chapter):
        if (chapterId == chapter) return;
        chapterId = chapter;
        events.add(ChapterEntered(chapter));
    }
  }
}
