import 'package:material_ui/material_ui.dart';

import '../content_text.dart';
import '../display_text.dart';
import '../strings.dart';
import '../theme/theme.dart';

/// A note from the game inside a chat, from neither side.
class SystemMessage extends StatelessWidget {
  const SystemMessage(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: Spacing.xl,
        vertical: Spacing.sm,
      ),
      child: Text(
        isolateDigitRuns(text),
        textAlign: TextAlign.center,
        style: TextStyles.small.copyWith(color: AppColors.turquoise),
      ),
    );
  }
}

/// A clue the player found: a solid turquoise edge and a pin.
class ClueLine extends StatelessWidget {
  const ClueLine(this.title, {super.key});

  final String title;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: Spacing.xl,
        vertical: Spacing.sm,
      ),
      child: MergeSemantics(
        child: Container(
          padding: const EdgeInsets.symmetric(
            horizontal: Spacing.md,
            vertical: Spacing.sm,
          ),
          decoration: BoxDecoration(
            border: Border.all(color: AppColors.turquoise),
            borderRadius: BorderRadius.circular(Radii.md),
          ),
          child: Row(
            children: [
              const Icon(
                Icons.push_pin_outlined,
                size: 20,
                color: AppColors.turquoise,
              ),
              const SizedBox(width: Spacing.sm),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      Strings.clue,
                      style: TextStyles.caption.copyWith(
                        color: AppColors.turquoise,
                      ),
                    ),
                    ContentText(title, style: TextStyles.small),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class DateSeparator extends StatelessWidget {
  const DateSeparator(this.date, {super.key});

  final String date;

  @override
  Widget build(BuildContext context) {
    const line = Expanded(child: Divider(color: AppColors.outline));
    return Padding(
      padding: const EdgeInsets.all(Spacing.md),
      child: Row(
        children: [
          line,
          Flexible(
            flex: 4,
            child: Semantics(
              header: true,
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: Spacing.sm),
                child: Text(
                  toPersianDigits(isolateDigitRuns(date)),
                  textAlign: TextAlign.center,
                  style: TextStyles.caption.copyWith(
                    color: AppColors.textMuted,
                  ),
                ),
              ),
            ),
          ),
          line,
        ],
      ),
    );
  }
}

/// Three dots that take turns, or stand still when motion is reduced.
class TypingIndicator extends StatefulWidget {
  const TypingIndicator({super.key, required this.name});

  final String name;

  @override
  State<TypingIndicator> createState() => _TypingIndicatorState();
}

class _TypingIndicatorState extends State<TypingIndicator>
    with SingleTickerProviderStateMixin {
  late final _controller = AnimationController(
    vsync: this,
    duration: Motion.typingCycle,
  );

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (MediaQuery.disableAnimationsOf(context)) {
      _controller
        ..stop()
        ..value = 0;
    } else if (!_controller.isAnimating) {
      _controller.repeat();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final still = MediaQuery.disableAnimationsOf(context);
    return Semantics(
      liveRegion: true,
      label: Strings.typing(widget.name),
      excludeSemantics: true,
      child: Padding(
        padding: const EdgeInsets.symmetric(
          horizontal: Spacing.lg,
          vertical: Spacing.sm,
        ),
        child: Row(
          children: [
            Flexible(
              child: ContentText(
                Strings.typing(widget.name),
                style: TextStyles.caption.copyWith(color: AppColors.textMuted),
              ),
            ),
            const SizedBox(width: Spacing.sm),
            AnimatedBuilder(
              animation: _controller,
              builder: (context, _) => Row(
                children: [
                  for (var i = 0; i < 3; i++)
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 2),
                      child: Opacity(
                        opacity: still || (_controller.value * 3).floor() == i
                            ? 1
                            : 0.35,
                        child: const CircleAvatar(
                          radius: 3,
                          backgroundColor: AppColors.turquoise,
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// The player's possible replies, one under the other.
class ChoiceButtons extends StatelessWidget {
  const ChoiceButtons({
    super.key,
    required this.options,
    required this.onChosen,
  });

  final List<String> options;

  /// Null disables the choices.
  final ValueChanged<int>? onChosen;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      container: true,
      explicitChildNodes: true,
      label: Strings.chooseReply,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final (i, option) in options.indexed)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: Spacing.xs),
              child: OutlinedButton(
                onPressed: onChosen == null ? null : () => onChosen!(i),
                style: OutlinedButton.styleFrom(
                  foregroundColor: AppColors.text,
                  side: const BorderSide(color: AppColors.amber),
                ),
                child: Text(
                  isolateDigitRuns(option),
                  textAlign: TextAlign.center,
                ),
              ),
            ),
        ],
      ),
    );
  }
}
