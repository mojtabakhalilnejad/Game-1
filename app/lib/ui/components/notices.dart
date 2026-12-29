import 'package:material_ui/material_ui.dart';

import '../strings.dart';
import '../theme/theme.dart';

class NoticeAction {
  const NoticeAction(this.label, this.onPressed, {this.primary = false});

  final String label;
  final VoidCallback onPressed;
  final bool primary;
}

/// A dialog whose every way out is a written choice. Show it with
/// `showDialog(barrierDismissible: false, ...)`.
class NoticeDialog extends StatelessWidget {
  const NoticeDialog({
    super.key,
    required this.title,
    required this.message,
    required this.actions,
  });

  /// The playthrough reached the engine's length limit. History stays
  /// readable, and nothing restarts unless the player chooses it.
  NoticeDialog.historyFull({
    Key? key,
    required VoidCallback onKeepReading,
    required VoidCallback onStartOver,
  }) : this(
         key: key,
         title: Strings.historyFullTitle,
         message: Strings.historyFullMessage,
         actions: [
           NoticeAction(Strings.keepReading, onKeepReading, primary: true),
           NoticeAction(Strings.startOver, onStartOver),
         ],
       );

  /// The save file was refused. It is kept.
  NoticeDialog.saveUnreadable({
    Key? key,
    required VoidCallback onRetry,
    required VoidCallback onStartOver,
  }) : this(
         key: key,
         title: Strings.saveUnreadableTitle,
         message: Strings.saveUnreadableMessage,
         actions: [
           NoticeAction(Strings.retry, onRetry, primary: true),
           NoticeAction(Strings.startOver, onStartOver),
         ],
       );

  final String title;
  final String message;
  final List<NoticeAction> actions;

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      scrollable: true,
      insetPadding: const EdgeInsets.all(Spacing.xl),
      title: Text(title),
      content: Text(message),
      actions: [
        for (final action in actions)
          action.primary
              ? FilledButton(
                  onPressed: action.onPressed,
                  child: Text(action.label),
                )
              : TextButton(
                  onPressed: action.onPressed,
                  child: Text(action.label),
                ),
      ],
    );
  }
}
