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
    this.wrong = false,
  });

  final String prompt;
  final Widget child;

  /// Null while the answer is incomplete.
  final VoidCallback? onSubmit;
  final Widget hints;

  /// The last answer was incorrect.
  final bool wrong;

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(Spacing.lg),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Semantics(header: true, child: ContentText(prompt)),
          const SizedBox(height: Spacing.md),
          child,
          const SizedBox(height: Spacing.md),
          if (wrong)
            Semantics(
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

/// A code field. Typed digits show in Persian; the engine accepts any digits.
class CodeInput extends StatelessWidget {
  const CodeInput({
    super.key,
    required this.controller,
    this.digitsOnly = true,
    this.onChanged,
    this.onSubmitted,
  });

  final TextEditingController controller;
  final bool digitsOnly;
  final ValueChanged<String>? onChanged;
  final ValueChanged<String>? onSubmitted;

  @override
  Widget build(BuildContext context) {
    return TextField(
      controller: controller,
      onChanged: onChanged,
      onSubmitted: onSubmitted,
      keyboardType: digitsOnly ? TextInputType.number : TextInputType.text,
      inputFormatters: [
        if (digitsOnly)
          FilteringTextInputFormatter.allow(RegExp('[0-9\u0660-\u0669۰-۹]')),
        // One character in, one out, so the cursor stays put.
        TextInputFormatter.withFunction(
          (_, value) => value.copyWith(text: toPersianDigits(value.text)),
        ),
      ],
      autocorrect: false,
      enableSuggestions: false,
      textAlign: TextAlign.center,
      // Numbers read left to right.
      textDirection: digitsOnly ? TextDirection.ltr : null,
      style: TextStyles.title.copyWith(fontSize: 28, letterSpacing: 0),
      decoration: const InputDecoration(labelText: Strings.codeLabel),
    );
  }
}

/// Hints in three steps. Shows the revealed ones and a button for the next.
class HintPanel extends StatelessWidget {
  const HintPanel({
    super.key,
    required this.revealed,
    required this.onRequest,
    this.total = 3,
  });

  /// Texts of the hints shown so far, in order.
  final List<String> revealed;
  final VoidCallback onRequest;
  final int total;

  @override
  Widget build(BuildContext context) {
    final done = revealed.length >= total;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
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
}
