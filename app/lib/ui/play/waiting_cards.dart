/// Cards for what waits for the player outside the messages.
library;

import 'package:material_ui/material_ui.dart';

import '../components/notices.dart';
import '../session/projection.dart';
import '../strings.dart';
import 'case_view.dart';

/// A call to answer, a puzzle, or a full history; nothing otherwise.
class WaitingCard extends StatelessWidget {
  const WaitingCard({super.key, required this.view});

  final CaseView view;

  @override
  Widget build(BuildContext context) {
    final state = view.session.state;
    if (view.interaction case AwaitCall(:final callerId)) {
      return InlineNotice(
        icon: Icons.call,
        message: Strings.callFrom(view.session.bundle.characterName(callerId)),
        actions: [
          NoticeAction(
            Strings.answerCall,
            () => openPendingCall(context, view),
            primary: true,
          ),
        ],
      );
    }
    if (view.interaction is AwaitPuzzle) {
      return InlineNotice(
        icon: Icons.extension_outlined,
        message: Strings.puzzleWaiting,
        actions: [
          NoticeAction(
            Strings.openPuzzle,
            () => openPuzzle(context, view),
            primary: true,
          ),
        ],
      );
    }
    if (view.isHistoryFull && state.game != null) {
      return InlineNotice(
        icon: Icons.inventory_2_outlined,
        title: Strings.historyFullTitle,
        message: Strings.historyFullMessage,
        actions: [
          NoticeAction(
            Strings.startOver,
            () => confirmStartOver(context, view),
          ),
        ],
      );
    }
    return const SizedBox.shrink();
  }
}
