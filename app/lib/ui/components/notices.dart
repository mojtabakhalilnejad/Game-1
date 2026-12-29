import 'package:material_ui/material_ui.dart';

import '../content_text.dart';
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

/// A notice in the page that does not stop the player.
class InlineNotice extends StatelessWidget {
  const InlineNotice({
    super.key,
    required this.icon,
    required this.message,
    this.title,
    this.actions = const [],
  });

  final IconData icon;
  final String? title;
  final String message;
  final List<NoticeAction> actions;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: Spacing.md,
        vertical: Spacing.xs,
      ),
      child: Semantics(
        container: true,
        explicitChildNodes: true,
        child: Material(
          color: AppColors.surface,
          borderRadius: BorderRadius.circular(Radii.md),
          child: Padding(
            padding: const EdgeInsets.all(Spacing.md),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: Spacing.sm,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(icon, color: AppColors.amber),
                    const SizedBox(width: Spacing.sm),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          if (title != null)
                            ContentText(title!, style: TextStyles.label),
                          ContentText(message, style: TextStyles.small),
                        ],
                      ),
                    ),
                  ],
                ),
                if (actions.isNotEmpty)
                  Wrap(
                    alignment: WrapAlignment.end,
                    spacing: Spacing.sm,
                    runSpacing: Spacing.xs,
                    children: [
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
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
