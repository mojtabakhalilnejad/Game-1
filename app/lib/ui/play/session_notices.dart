import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../components/notices.dart';
import '../strings.dart';
import 'case_view.dart';

/// Notices that do not stop play: a failed write and a recovered save.
class SessionNotices extends StatefulWidget {
  const SessionNotices({super.key, required this.view});

  final CaseView view;

  @override
  State<SessionNotices> createState() => _SessionNoticesState();
}

class _SessionNoticesState extends State<SessionNotices> {
  @override
  Widget build(BuildContext context) {
    final view = widget.view;
    final session = view.session;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (session.state.unsaved != null)
          InlineNotice(
            icon: Icons.sync_problem,
            message: Strings.writeFailed,
            actions: [
              NoticeAction(Strings.retry, () => unawaited(session.retry())),
            ],
          ),
        if (session.recoveredFromBackup && !view.recoveryDismissed)
          InlineNotice(
            icon: Icons.history,
            message: Strings.recovered,
            actions: [
              NoticeAction(
                Strings.gotIt,
                () => setState(() => view.recoveryDismissed = true),
              ),
            ],
          ),
      ],
    );
  }
}
