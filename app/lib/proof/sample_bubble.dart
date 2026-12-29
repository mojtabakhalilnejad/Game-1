import 'package:material_ui/material_ui.dart';

import '../ui/display_text.dart';
import 'sample_messages.dart';
import '../ui/theme/theme.dart';

/// The bubble the benchmark scrolls.
class SampleBubble extends StatelessWidget {
  const SampleBubble({super.key, required this.message});

  final SampleMessage message;

  @override
  Widget build(BuildContext context) {
    final outgoing = message.outgoing;
    return Align(
      // "Start" is the right edge in right-to-left layout.
      alignment: outgoing
          ? AlignmentDirectional.centerStart
          : AlignmentDirectional.centerEnd,
      child: FractionallySizedBox(
        widthFactor: 0.85,
        child: Align(
          alignment: outgoing
              ? AlignmentDirectional.centerStart
              : AlignmentDirectional.centerEnd,
          child: Container(
            margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(
              color: outgoing ? AppColors.surfaceWarm : AppColors.surface,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  isolateDigitRuns(message.text),
                  textDirection: startsLeftToRight(message.text)
                      ? TextDirection.ltr
                      : TextDirection.rtl,
                ),
                Text(
                  message.time,
                  style: const TextStyle(
                    fontSize: 11,
                    color: AppColors.turquoise,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
