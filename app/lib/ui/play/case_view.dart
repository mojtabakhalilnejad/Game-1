/// What the screens of one case share, and how they open each other.
library;

import 'dart:async';

import 'package:detective_engine/detective_engine.dart';
import 'package:material_ui/material_ui.dart';

import '../components/app_bars.dart';
import '../components/notices.dart';
import '../components/states.dart';
import '../session/game_session.dart';
import '../session/projection.dart';
import '../strings.dart';
import 'call_screen.dart';
import 'case_screen.dart';

/// The screen of the puzzle the player is on. It plays through [GameSession].
typedef PuzzleScreenBuilder = Widget Function(
  BuildContext context,
  GameSession session,
);

/// The honest stand-in until puzzle screens exist.
Widget puzzleNotBuilt(BuildContext context, GameSession session) =>
    const Scaffold(
      appBar: GameAppBar(title: Strings.puzzleTitle),
      body: EmptyState(
        icon: Icons.construction,
        title: Strings.puzzleNotBuiltTitle,
        message: Strings.puzzleNotBuiltMessage,
      ),
    );

class CaseView {
  CaseView(this.session, this.puzzleBuilder);

  final GameSession session;
  final PuzzleScreenBuilder puzzleBuilder;

  /// The step whose call has already rung, so that leaving the call screen
  /// does not bring it straight back.
  HistoryStep? rang;

  bool recoveryDismissed = false;

  bool get isHistoryFull => session.state is SessionHistoryFull;

  /// What the player can do now, or null if nothing can be done.
  Interaction? get interaction => switch (session.state) {
    SessionPlaying(:final game) => interactionOf(game),
    _ => null,
  };
}

const _caseRoute = 'case';

/// False once another screen was pushed or this one popped, even before the
/// next frame: a second tap must not navigate again.
bool isOnTop(BuildContext context) => ModalRoute.of(context)?.isCurrent ?? true;

void openCase(BuildContext context, CaseView view) {
  if (!isOnTop(context)) return;
  unawaited(
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        settings: const RouteSettings(name: _caseRoute),
        builder: (_) => CaseScreen(view: view),
      ),
    ),
  );
}

void backToCase(BuildContext context) => Navigator.of(context)
    .popUntil((route) => route.settings.name == _caseRoute || route.isFirst);

void backHome(BuildContext context) =>
    Navigator.of(context).popUntil((route) => route.isFirst);

void _push(BuildContext context, WidgetBuilder builder) {
  if (!isOnTop(context)) return;
  unawaited(
    Navigator.of(context).push(MaterialPageRoute<void>(builder: builder)),
  );
}

void openPuzzle(BuildContext context, CaseView view) =>
    _push(context, (context) => view.puzzleBuilder(context, view.session));

/// Opens the call that is waiting, if one is.
void openPendingCall(BuildContext context, CaseView view) {
  final state = view.session.state;
  if (state is! SessionPlaying) return;
  if (interactionOf(state.game) case final AwaitCall call) {
    view.rang = state.game.history.last;
    _push(
      context,
      (_) => CallScreen(
        view: view,
        callerId: call.callerId,
        transcriptKey: call.transcriptKey,
        assetId: call.assetId,
        step: state.step,
      ),
    );
  }
}

/// Opens a call that has just arrived, once.
void ringIfDue(BuildContext context, CaseView view) {
  final state = view.session.state;
  if (view.interaction is AwaitCall &&
      !identical(view.rang, state.game?.history.last)) {
    openPendingCall(context, view);
  }
}

/// A call from the history, to read again.
void openTranscript(BuildContext context, CaseView view, CallItem call) =>
    _push(
      context,
      (_) => CallScreen(
        view: view,
        callerId: call.callerId,
        transcriptKey: call.transcriptKey,
        assetId: call.assetId,
      ),
    );

/// Asks first; then starts over and returns to the case.
Future<void> confirmStartOver(BuildContext context, CaseView view) async {
  final yes = await showDialog<bool>(
    context: context,
    builder: (context) => NoticeDialog(
      title: Strings.startOverQuestion,
      message: Strings.startOverExplain,
      actions: [
        NoticeAction(
          Strings.cancel,
          () => Navigator.pop(context, false),
          primary: true,
        ),
        NoticeAction(Strings.startOver, () => Navigator.pop(context, true)),
      ],
    ),
  );
  if (yes != true || !context.mounted) return;
  final navigator = Navigator.of(context);
  final messenger = ScaffoldMessenger.of(context);
  // The history changes, so no chat of the old one may stay open.
  navigator.popUntil(
    (route) => route.settings.name == _caseRoute || route.isFirst,
  );
  if (await view.session.startOver()) {
    view.recoveryDismissed = false;
  } else {
    messenger.showSnackBar(
      const SnackBar(content: Text(Strings.startOverFailed)),
    );
  }
}
