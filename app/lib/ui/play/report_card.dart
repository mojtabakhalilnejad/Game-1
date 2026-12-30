/// The detective's report card on the ending.
library;

import 'package:detective_engine/detective_engine.dart';
import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import '../content_text.dart';
import '../session/case_bundle.dart';
import '../session/game_session.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'case_view.dart';

/// Shown for a finished game of a case that gives a score.
class ReportCard extends StatefulWidget {
  const ReportCard({super.key, required this.view});

  final CaseView view;

  @override
  State<ReportCard> createState() => _ReportCardState();
}

class _ReportCardState extends State<ReportCard> {
  late final ValueListenable<Report?> _report;

  @override
  void initState() {
    super.initState();
    final session = widget.view.session;
    _report = session.report(session.state.game!);
  }

  @override
  Widget build(BuildContext context) => ValueListenableBuilder(
    valueListenable: _report,
    builder: (context, report, _) {
      if (report == null) {
        return const _Note(Icons.hourglass_empty, Strings.reportPreparing);
      }
      return switch (report.score) {
        final Scored score => _Card(widget.view.session.bundle, score),
        NotScored(reason: NoScore.noRubric) => const SizedBox.shrink(),
        NotScored(reason: NoScore.versionsChanged) => const _Note(
          Icons.info_outline,
          Strings.reportOldVersion,
        ),
        _ => const _Note(Icons.info_outline, Strings.reportFailed),
      };
    },
  );
}

/// In place of the card.
class _Note extends StatelessWidget {
  const _Note(this.icon, this.text);

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) => Semantics(
    container: true,
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: Spacing.sm,
      children: [
        Icon(icon, color: AppColors.textMuted),
        Expanded(child: Text(text, style: TextStyles.small)),
      ],
    ),
  );
}

class _Card extends StatelessWidget {
  const _Card(this.bundle, this.score);

  final CaseBundle bundle;
  final Scored score;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: Spacing.md,
    children: [
      const Divider(height: 1, color: AppColors.outline),
      Semantics(
        header: true,
        child: const Text(
          Strings.reportCard,
          textAlign: TextAlign.center,
          style: TextStyles.title,
        ),
      ),
      Semantics(
        header: true,
        child: Text(
          Strings.outOf(score.total, scoreTotal),
          textAlign: TextAlign.center,
          style: TextStyles.display.copyWith(color: AppColors.amber),
        ),
      ),
      for (final section in score.sections) _Section(bundle, section),
      // Shown at none too, so that the total is seen to add up.
      if (bundle.scenario.scoring?.hintCost != null)
        MergeSemantics(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: Spacing.sm,
            children: [
              Expanded(
                child: Text(
                  Strings.hintsTaken(score.hintsUsed),
                  style: TextStyles.label,
                ),
              ),
              Flexible(
                child: Text(
                  Strings.hintDeduction(score.hintPoints),
                  textAlign: TextAlign.end,
                  style: TextStyles.label,
                ),
              ),
            ],
          ),
        ),
      const Divider(height: 1, color: AppColors.outline),
    ],
  );
}

/// Title, points, a bar and the case's lines; one node for a screen reader.
class _Section extends StatelessWidget {
  const _Section(this.bundle, this.section);

  final CaseBundle bundle;
  final SectionScore section;

  @override
  Widget build(BuildContext context) {
    final title = bundle.text(section.titleKey);
    final points = Strings.outOf(section.points, section.max);
    // A criterion may have neither line.
    final lines = [
      for (final criterion in section.criteria)
        if ((criterion.met ? criterion.metKey : criterion.missedKey)
            case final key?)
          (met: criterion.met, text: bundle.text(key)),
    ];
    return Semantics(
      container: true,
      label: [
        '$title، $points',
        for (final line in lines)
          '${line.met ? Strings.criterionMet : Strings.criterionMissed}: '
              '${line.text}',
      ].join('\n'),
      child: ExcludeSemantics(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: Spacing.sm,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: Spacing.sm,
              children: [
                Expanded(child: ContentText(title, style: TextStyles.label)),
                Text(points, style: TextStyles.label),
              ],
            ),
            LinearProgressIndicator(
              value: section.max == 0 ? 0 : section.points / section.max,
              minHeight: Spacing.sm,
              color: AppColors.amber,
              backgroundColor: AppColors.ink,
              borderRadius: BorderRadius.circular(Radii.sm),
            ),
            for (final line in lines)
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: Spacing.sm,
                children: [
                  // Told apart by shape, not by colour alone.
                  Icon(
                    line.met ? Icons.check_circle : Icons.highlight_off,
                    size: 20,
                    color: line.met ? AppColors.turquoise : AppColors.textMuted,
                  ),
                  Expanded(
                    child: ContentText(line.text, style: TextStyles.small),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}
