/// The report card's one line about the personal record.
library;

import 'package:detective_engine/detective_engine.dart';
import 'package:material_ui/material_ui.dart';

import '../session/record_standing.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'case_view.dart';

class RecordLine extends StatefulWidget {
  const RecordLine({super.key, required this.view});

  final CaseView view;

  @override
  State<RecordLine> createState() => _RecordLineState();
}

class _RecordLineState extends State<RecordLine> {
  late final Future<RecordStanding?> _standing;

  @override
  void initState() {
    super.initState();
    final session = widget.view.session;
    _standing = session.standing(session.state.game!);
  }

  @override
  Widget build(BuildContext context) => FutureBuilder(
    future: _standing,
    builder: (context, snapshot) {
      final standing = snapshot.data;
      if (standing == null) return const SizedBox.shrink();
      final (icon, text) = switch (standing) {
        NewBest() => (Icons.trending_up, Strings.standingNewBest),
        EqualToBest() => (Icons.drag_handle, Strings.standingEqual),
        BelowBest(:final best) => (
          Icons.trending_down,
          Strings.standingBelow(best, scoreTotal),
        ),
        DoesNotCount(:final reason) => (
          Icons.info_outline,
          Strings.doesNotCount(reason),
        ),
        OlderRubric() => (Icons.info_outline, Strings.olderRubric),
        NotWritten() => (Icons.sync_problem, Strings.standingNotWritten),
        RecordUnavailable() => (
          Icons.error_outline,
          Strings.standingUnavailable,
        ),
      };
      return Semantics(
        container: true,
        liveRegion: true,
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: Spacing.sm,
          children: [
            Icon(icon, color: AppColors.turquoise),
            Expanded(child: Text(text, style: TextStyles.small)),
          ],
        ),
      );
    },
  );
}
