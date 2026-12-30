import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../content_text.dart';
import '../display_text.dart';
import '../strings.dart';
import '../theme/theme.dart';

/// What every puzzle shares: question, the puzzle itself, the wrong-answer
/// note, the submit button and the hints. Scrolls as one.
class PuzzleFrame extends StatelessWidget {
  const PuzzleFrame({
    super.key,
    required this.prompt,
    required this.child,
    required this.onSubmit,
    required this.hints,
    this.lead,
    this.wrong = false,
    this.attempt = 0,
  });

  /// Above the question: notices, what the question is about.
  final Widget? lead;
  final String prompt;
  final Widget child;

  /// Null while the answer is incomplete or cannot be given.
  final VoidCallback? onSubmit;
  final Widget hints;

  /// The last answer was incorrect.
  final bool wrong;

  /// Differs for each wrong answer, so that each one is announced.
  final int attempt;

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(Spacing.lg),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (lead != null) ...[lead!, const SizedBox(height: Spacing.md)],
          Semantics(header: true, child: ContentText(prompt)),
          const SizedBox(height: Spacing.md),
          child,
          const SizedBox(height: Spacing.md),
          if (wrong)
            Semantics(
              key: ValueKey(attempt),
              container: true,
              liveRegion: true,
              child: const Padding(
                padding: EdgeInsets.only(bottom: Spacing.md),
                child: Row(
                  children: [
                    Icon(Icons.error_outline, color: AppColors.amber),
                    SizedBox(width: Spacing.sm),
                    Expanded(child: Text(Strings.wrongAnswer)),
                  ],
                ),
              ),
            ),
          FilledButton(onPressed: onSubmit, child: const Text(Strings.submit)),
          const SizedBox(height: Spacing.lg),
          hints,
        ],
      ),
    );
  }
}

/// A code field. What is typed is what is submitted: nothing is filtered or
/// cut.
class CodeInput extends StatelessWidget {
  const CodeInput({
    super.key,
    required this.controller,
    this.numeric = true,
    this.persianDigits = true,
    this.errorText,
    this.onChanged,
    this.onSubmitted,
  });

  final TextEditingController controller;

  /// Picks the keyboard, nothing else.
  final bool numeric;

  /// Show typed digits in Persian. Only where the answer is compared with any
  /// kind of digit alike, as this changes the text that is submitted.
  final bool persianDigits;
  final String? errorText;
  final ValueChanged<String>? onChanged;
  final ValueChanged<String>? onSubmitted;

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder(
      valueListenable: controller,
      builder: (context, value, _) => TextField(
        controller: controller,
        onChanged: onChanged,
        onSubmitted: onSubmitted,
        keyboardType: numeric ? TextInputType.number : TextInputType.text,
        textInputAction: TextInputAction.done,
        // A single-line field would silently drop pasted line breaks.
        maxLines: null,
        inputFormatters: [
          // One character in, one out, so the cursor stays put.
          if (persianDigits)
            TextInputFormatter.withFunction(
              (_, value) => value.copyWith(text: toPersianDigits(value.text)),
            ),
        ],
        autocorrect: false,
        enableSuggestions: false,
        smartDashesType: SmartDashesType.disabled,
        smartQuotesType: SmartQuotesType.disabled,
        textAlign: TextAlign.center,
        // Groups of digits must not swap places, as they would right to left.
        textDirection: startsRightToLeft(value.text)
            ? TextDirection.rtl
            : TextDirection.ltr,
        style: TextStyles.title.copyWith(fontSize: 28, letterSpacing: 0),
        decoration: InputDecoration(
          labelText: Strings.codeLabel,
          errorText: errorText,
          errorMaxLines: 4,
        ),
      ),
    );
  }
}

/// One of several answers, of which one can be picked.
class ChoiceTile extends StatelessWidget {
  const ChoiceTile({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: Spacing.sm),
      child: MergeSemantics(
        child: Semantics(
          inMutuallyExclusiveGroup: true,
          checked: selected,
          child: Material(
            color: AppColors.surface,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(Radii.md),
              side: BorderSide(
                color: selected ? AppColors.amber : AppColors.outline,
                width: selected ? 2 : 1,
              ),
            ),
            clipBehavior: Clip.antiAlias,
            child: InkWell(
              onTap: onTap,
              child: ConstrainedBox(
                constraints: const BoxConstraints(minHeight: Sizes.touch),
                child: Padding(
                  padding: const EdgeInsets.all(Spacing.md),
                  child: Row(
                    children: [
                      Icon(
                        selected
                            ? Icons.radio_button_checked
                            : Icons.radio_button_unchecked,
                        color: selected ? AppColors.amber : AppColors.outline,
                      ),
                      const SizedBox(width: Spacing.md),
                      Expanded(child: ContentText(label)),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Hints in steps. Shows the revealed ones and a button for the next.
class HintPanel extends StatelessWidget {
  const HintPanel({
    super.key,
    required this.revealed,
    required this.onRequest,
    this.total = 3,
    this.costNote,
    this.rereadNote,
  });

  /// What the next hint takes, said before it is asked for.
  final String? costNote;

  /// Said under the shown hints.
  final String? rereadNote;

  /// Texts of the hints shown so far, in order.
  final List<String> revealed;

  /// Null where no more can be asked.
  final VoidCallback? onRequest;
  final int total;

  @override
  Widget build(BuildContext context) {
    final done = revealed.length >= total;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.only(bottom: Spacing.sm),
          child: Text(
            Strings.hintCount(revealed.length, total),
            style: TextStyles.caption.copyWith(color: AppColors.textMuted),
          ),
        ),
        for (final (i, hint) in revealed.indexed)
          Semantics(
            liveRegion: i == revealed.length - 1,
            container: true,
            child: Padding(
              padding: const EdgeInsets.only(bottom: Spacing.sm),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    Strings.hint(i + 1),
                    style: TextStyles.label.copyWith(
                      color: AppColors.turquoise,
                    ),
                  ),
                  ContentText(hint, style: TextStyles.small),
                ],
              ),
            ),
          ),
        if (rereadNote != null && revealed.isNotEmpty)
          _note(rereadNote!, AppColors.textMuted),
        if (costNote != null && !done) _note(costNote!, AppColors.amber),
        OutlinedButton.icon(
          onPressed: done ? null : onRequest,
          icon: const Icon(Icons.lightbulb_outline),
          label: Text(
            done
                ? Strings.allHintsShown
                : Strings.showHint(revealed.length + 1, total),
            textAlign: TextAlign.center,
          ),
        ),
      ],
    );
  }

  Widget _note(String text, Color color) => Padding(
    padding: const EdgeInsets.only(bottom: Spacing.sm),
    child: Text(text, style: TextStyles.small.copyWith(color: color)),
  );
}
