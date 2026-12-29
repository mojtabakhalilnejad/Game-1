import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../components/app_bars.dart';
import '../components/chat_list_row.dart';
import '../components/notices.dart';
import '../components/states.dart';
import '../content_text.dart';
import '../session/game_session.dart';
import '../session/projection.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'case_view.dart';
import 'chat_screen.dart';
import 'session_notices.dart';
import 'waiting_cards.dart';
import 'watches_case.dart';

/// A case: messages, evidence and notebook.
class CaseScreen extends StatefulWidget {
  const CaseScreen({super.key, required this.view});

  final CaseView view;

  @override
  State<CaseScreen> createState() => _CaseScreenState();
}

class _CaseScreenState extends State<CaseScreen> with WatchesCase {
  int _tab = 0;

  @override
  CaseView get view => widget.view;

  @override
  void check() {
    if (onScreen) ringIfDue(context, view);
  }

  @override
  Widget build(BuildContext context) {
    final session = view.session;
    final bundle = session.bundle;
    final title = bundle.text(bundle.scenario.info.titleKey);
    final state = session.state;

    final Widget? blocked = switch (state) {
      SessionLoading() => const LoadingState(),
      SessionRefused() => NoticeDialog.saveUnreadable(
        onRetry: () => unawaited(session.retry()),
        onStartOver: () => unawaited(confirmStartOver(context, view)),
      ),
      SessionHistoryFull(game: null) => NoticeDialog(
        title: Strings.historyFullTitle,
        message: Strings.historyUnreadableMessage,
        actions: [
          NoticeAction(
            Strings.startOver,
            () => unawaited(confirmStartOver(context, view)),
            primary: true,
          ),
          NoticeAction(Strings.returnHome, () => backHome(context)),
        ],
      ),
      _ => null,
    };
    if (blocked != null) {
      return Scaffold(
        appBar: GameAppBar(title: title),
        body: blocked,
      );
    }

    final unread = session.threads.fold(0, (sum, t) => sum + t.unread);
    // Back leaves another tab for the messages, then the case.
    return PopScope(
      canPop: _tab == 0,
      onPopInvokedWithResult: (popped, _) {
        if (!popped) setState(() => _tab = 0);
      },
      child: Scaffold(
        appBar: GameAppBar(title: title),
        body: switch (_tab) {
          0 => _ThreadList(view: view),
          1 => const EmptyState(
            icon: Icons.folder_outlined,
            title: Strings.evidenceSoonTitle,
            message: Strings.soonMessage,
          ),
          _ => const EmptyState(
            icon: Icons.menu_book_outlined,
            title: Strings.notebookSoonTitle,
            message: Strings.soonMessage,
          ),
        },
        bottomNavigationBar: GameBottomNav(
          selected: _tab,
          onSelected: (tab) => setState(() => _tab = tab),
          items: [
            NavItem(
              icon: Icons.chat_bubble_outline,
              label: Strings.navMessages,
              badge: unread,
            ),
            const NavItem(
              icon: Icons.folder_outlined,
              label: Strings.navEvidence,
            ),
            const NavItem(
              icon: Icons.menu_book_outlined,
              label: Strings.navNotebook,
            ),
          ],
        ),
      ),
    );
  }
}

class _ThreadList extends StatelessWidget {
  const _ThreadList({required this.view});

  final CaseView view;

  @override
  Widget build(BuildContext context) {
    final session = view.session;
    final state = session.state;
    final threads = session.threads;
    final waiting = switch (view.interaction) {
      AwaitContinue(:final threadId) => threadId,
      AwaitChoice(:final threadId) => threadId,
      _ => null,
    };
    return ListView.builder(
      padding: const EdgeInsets.symmetric(vertical: Spacing.sm),
      itemCount: threads.length + 1,
      itemBuilder: (context, i) {
        if (i == 0) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SessionNotices(view: view),
              if (state is SessionEnded)
                EndingCard(view: view, endingId: state.endingId),
              WaitingCard(view: view),
            ],
          );
        }
        final thread = threads[i - 1];
        return ChatListRow(
          name: session.bundle.threadTitle(thread.id),
          preview: _preview(thread.last),
          unread: thread.unread,
          waiting: thread.id == waiting,
          onTap: () => openThread(context, view, thread.id),
        );
      },
    );
  }

  String _preview(ChatItem? item) {
    final bundle = view.session.bundle;
    return switch (item) {
      MessageItem(:final textKey, :final outgoing) =>
        outgoing
            ? '${Strings.you}: ${bundle.text(textKey)}'
            : bundle.text(textKey),
      CallItem() => Strings.call,
      _ => Strings.noMessages,
    }.replaceAll('\n', ' ');
  }
}

/// The ending's title and text, from the case.
class EndingCard extends StatelessWidget {
  const EndingCard({super.key, required this.view, required this.endingId});

  final CaseView view;
  final String endingId;

  @override
  Widget build(BuildContext context) {
    final bundle = view.session.bundle;
    final ending = bundle.scenario.endings[endingId];
    return Card(
      margin: const EdgeInsets.all(Spacing.md),
      color: AppColors.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(Radii.lg),
        side: const BorderSide(color: AppColors.amber),
      ),
      child: Padding(
        padding: const EdgeInsets.all(Spacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: Spacing.md,
          children: [
            Text(
              Strings.caseEnded,
              style: TextStyles.caption.copyWith(color: AppColors.amber),
            ),
            Semantics(
              header: true,
              child: ContentText(
                bundle.text(ending?.titleKey),
                style: TextStyles.title,
              ),
            ),
            for (final line in bundle.text(ending?.textKey).split('\n'))
              ContentText(line),
            FilledButton(
              onPressed: () => backHome(context),
              child: const Text(Strings.returnHome),
            ),
            OutlinedButton(
              onPressed: () => unawaited(confirmStartOver(context, view)),
              child: const Text(Strings.startOver),
            ),
          ],
        ),
      ),
    );
  }
}
