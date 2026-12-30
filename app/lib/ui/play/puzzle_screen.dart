/// The screen of one puzzle, for all five types.
library;

import 'dart:async';

import 'package:detective_engine/detective_engine.dart';
import 'package:flutter/gestures.dart' show kDoubleTapTimeout;
import 'package:material_ui/material_ui.dart';

import '../components/app_bars.dart';
import '../components/notices.dart';
import '../components/puzzle.dart';
import '../session/game_session.dart';
import '../session/projection.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'case_view.dart';
import 'chat_screen.dart';
import 'evidence.dart';
import 'puzzle_bodies.dart';
import 'session_notices.dart';

/// The default `HomeScreen.puzzleBuilder`.
Widget puzzleScreen(BuildContext context, CaseView view) =>
    PuzzleScreen(view: view);

/// The puzzle the player is on when this opens. Its draft answer stays in the
/// session; solved or not is read from the engine's state.
class PuzzleScreen extends StatefulWidget {
  const PuzzleScreen({super.key, required this.view});

  final CaseView view;

  @override
  State<PuzzleScreen> createState() => _PuzzleScreenState();
}

class _PuzzleScreenState extends State<PuzzleScreen> {
  Puzzle? _puzzle;
  TextEditingController? _code;

  /// The action count after the last wrong answer, while the draft is as it
  /// was then.
  int? _wrongAt;

  /// Runs just after a hint is shown. A double tap has frames between its two
  /// taps, so the step alone would let the second one take another hint.
  Timer? _hintShown;

  GameSession get _session => widget.view.session;

  @override
  void initState() {
    super.initState();
    final scenario = _session.bundle.scenario;
    final node = scenario.nodes[_session.state.game?.state.nodeId];
    if (node is PuzzleNode) _puzzle = scenario.puzzles[node.puzzle];
    if (_puzzle case CodePuzzle(:final id)) {
      final code = TextEditingController(
        text: _session.drafts[id] as String? ?? '',
      );
      var last = code.text;
      code.addListener(() {
        // The cursor moving changes nothing.
        if (code.text == last) return;
        last = code.text;
        _edit(last);
      });
      _code = code;
    }
  }

  @override
  void dispose() {
    _code?.dispose();
    _hintShown?.cancel();
    super.dispose();
  }

  void _edit(Object draft) => setState(() {
    _session.drafts[_puzzle!.id] = draft;
    _wrongAt = null;
  });

  Future<void> _submit(GameAction action, int step) async {
    if (!isOnTop(context)) return;
    if (action is SubmitAccusation) {
      final yes = await showDialog<bool>(
        context: context,
        builder: (context) => NoticeDialog(
          title: Strings.accusationQuestion,
          message: _report(action),
          actions: [
            NoticeAction(
              Strings.reviewReport,
              () => Navigator.pop(context, false),
              primary: true,
            ),
            NoticeAction(
              Strings.fileReport,
              () => Navigator.pop(context, true),
            ),
          ],
        ),
      );
      if (yes != true || !mounted) return;
    }
    _apply(action, step);
  }

  String _report(SubmitAccusation action) {
    final bundle = _session.bundle;
    final puzzle = _puzzle! as AccusationPuzzle;
    return [
      for (final field in puzzle.fields)
        '${bundle.text(field.promptKey)}\n'
            '${bundle.text(field.options.firstWhere((o) => o.id == action.answers[field.id]).labelKey)}',
      Strings.accusationFinal,
    ].join('\n\n');
  }

  /// What the next hint would take off this run's score, in words. Null where
  /// hints cost nothing or the run gets no score.
  String? _hintCostNote() {
    final game = _session.state.game!;
    final scenario = _session.bundle.scenario;
    if (scenario.scoring?.hintCost == null || game.hasReplayBase) return null;
    final cost = nextHintCost(scenario, game.state);
    return cost == 0 ? Strings.nextHintFree : Strings.nextHintCosts(cost);
  }

  Future<void> _hint(int step) async {
    if (!isOnTop(context) || (_hintShown?.isActive ?? false)) return;
    final puzzle = _puzzle!;
    final shown = _session.state.game!.state.hintsUsed[puzzle.id] ?? 0;
    if (puzzle.hints.length > 1 && shown == puzzle.hints.length - 1) {
      final yes = await showDialog<bool>(
        context: context,
        builder: (context) => NoticeDialog(
          title: Strings.lastHintQuestion,
          message: [Strings.lastHintExplain, ?_hintCostNote()].join('\n'),
          actions: [
            NoticeAction(
              Strings.cancel,
              () => Navigator.pop(context, false),
              primary: true,
            ),
            NoticeAction(
              Strings.showLastHint,
              () => Navigator.pop(context, true),
            ),
          ],
        ),
      );
      if (yes != true || !mounted) return;
    }
    _hintShown = Timer(kDoubleTapTimeout, () {});
    _apply(const RequestHint(), step);
  }

  /// [step] was taken when the button was built, so a second tap does nothing.
  void _apply(GameAction action, int step) {
    final result = _session.apply(action, step: step);
    if (result == null) return;
    final full = _session.state is SessionHistoryFull;
    if (result.rejection != null && !full) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text(Strings.actionRefused)));
      return;
    }
    if (result.events.any((e) => e is AnswerIncorrect)) {
      setState(() => _wrongAt = _session.state.game!.state.actionCount);
    }
    // Said at once: the action that filled the history was the last one.
    if (full) unawaited(_historyFull());
  }

  Future<void> _historyFull() => showDialog<void>(
    context: context,
    barrierDismissible: false,
    builder: (dialog) => NoticeDialog.historyFull(
      onKeepReading: () {
        Navigator.pop(dialog);
        backToCase(context);
      },
      onStartOver: () {
        Navigator.pop(dialog);
        unawaited(confirmStartOver(context, widget.view));
      },
    ),
  );

  /// To the chat where the story goes on.
  void _backToChat() {
    if (!isOnTop(context)) return;
    final target = switch (widget.view.interaction) {
      AwaitContinue(:final threadId) => threadId,
      AwaitChoice(:final threadId) => threadId,
      AwaitCall(:final threadId) => threadId,
      _ => null,
    };
    final navigator = Navigator.of(context);
    backToCase(context);
    if (target != null) {
      unawaited(navigator.push(chatRoute(widget.view, target)));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: const GameAppBar(title: Strings.puzzleTitle),
      body: SafeArea(
        child: ListenableBuilder(
          listenable: _session,
          builder: (context, _) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SessionNotices(view: widget.view),
              Expanded(child: _body()),
            ],
          ),
        ),
      ),
    );
  }

  Widget _body() {
    final puzzle = _puzzle;
    final state = _session.state;
    final game = state.game;
    // Gone for a moment while the case starts over.
    if (puzzle == null || game == null) return const SizedBox.shrink();
    if (game.state.solvedPuzzles.contains(puzzle.id)) return _solved(puzzle);

    final step = state is SessionPlaying ? state.step : null;
    final answer = puzzleAnswer(puzzle, _session.drafts[puzzle.id], game);
    final revealed = game.engine.revealedHints(game.state, puzzle.id);
    final full = state is SessionHistoryFull;
    final costNote = _hintCostNote();
    return PuzzleFrame(
      prompt: _session.bundle.text(puzzle.promptKey),
      lead: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: Spacing.md,
        children: [
          if (full) _fullNotice(),
          OutlinedButton.icon(
            onPressed: () {
              if (!isOnTop(context)) return;
              unawaited(
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => EvidenceScreen(view: widget.view),
                  ),
                ),
              );
            },
            icon: const Icon(Icons.folder_outlined),
            label: const Text(Strings.seeEvidence),
          ),
          if (puzzle is ContradictionPuzzle)
            StatementCard(bundle: _session.bundle, puzzle: puzzle),
        ],
      ),
      wrong: _wrongAt == game.state.actionCount,
      attempt: game.state.actionCount,
      onSubmit: step == null || answer == null
          ? null
          : () => unawaited(_submit(answer, step)),
      hints: HintPanel(
        revealed: [for (final key in revealed) _session.bundle.text(key)],
        total: puzzle.hints.length,
        costNote: step == null ? null : costNote,
        rereadNote: costNote == null ? null : Strings.rereadFree,
        onRequest: step == null ? null : () => unawaited(_hint(step)),
      ),
      child: PuzzleBody(
        bundle: _session.bundle,
        game: game,
        puzzle: puzzle,
        draft: _session.drafts[puzzle.id],
        onDraft: _edit,
        code: _code,
        onSubmitCode: () {
          final now = puzzleAnswer(puzzle, _session.drafts[puzzle.id], game);
          if (step != null && now != null) unawaited(_submit(now, step));
        },
      ),
    );
  }

  Widget _fullNotice() => InlineNotice(
    icon: Icons.inventory_2_outlined,
    title: Strings.historyFullTitle,
    message: Strings.historyFullMessage,
    actions: [
      NoticeAction(
        Strings.startOver,
        () => unawaited(confirmStartOver(context, widget.view)),
      ),
    ],
  );

  Widget _solved(Puzzle puzzle) {
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(Spacing.xl),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          spacing: Spacing.lg,
          children: [
            const Icon(
              Icons.check_circle_outline,
              size: 64,
              color: AppColors.turquoise,
            ),
            Semantics(
              liveRegion: true,
              header: true,
              child: Text(
                // A filed report is not said to be right or wrong.
                puzzle is AccusationPuzzle
                    ? Strings.reportFiled
                    : Strings.solved,
                textAlign: TextAlign.center,
                style: TextStyles.title,
              ),
            ),
            if (_session.state is SessionHistoryFull) _fullNotice(),
            FilledButton(
              onPressed: _backToChat,
              child: const Text(Strings.backToChat),
            ),
          ],
        ),
      ),
    );
  }
}
