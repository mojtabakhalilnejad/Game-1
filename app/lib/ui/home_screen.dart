import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'case_library.dart';
import 'components/app_bars.dart';
import 'components/states.dart';
import 'content_text.dart';
import 'play/case_view.dart';
import 'play/puzzle_screen.dart';
import 'session/game_session.dart';
import 'strings.dart';
import 'theme/theme.dart';

/// The case list. The first frame does not wait for the cases.
class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    this.footer,
    this.load = loadLibrary,
    this.puzzleBuilder = puzzleScreen,
  });

  final Widget? footer;
  final LibraryLoader load;
  final PuzzleScreenBuilder puzzleBuilder;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  List<CaseView>? _cases;
  bool _failed = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    setState(() => _failed = false);
    try {
      final sessions = await widget.load();
      if (!mounted) return;
      setState(() {
        _cases = [
          for (final session in sessions)
            CaseView(session, widget.puzzleBuilder),
        ];
      });
      for (final session in sessions) {
        unawaited(session.open());
      }
    } catch (error, stack) {
      FlutterError.reportError(
        FlutterErrorDetails(exception: error, stack: stack, silent: true),
      );
      if (mounted) setState(() => _failed = true);
    }
  }

  @override
  void dispose() {
    for (final view in _cases ?? const <CaseView>[]) {
      view.session.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final cases = _cases;
    return Scaffold(
      appBar: const GameAppBar(title: Strings.appTitle),
      body: switch (cases) {
        _ when _failed => ErrorState(
          message: Strings.loadFailed,
          onRetry: _load,
        ),
        null => const LoadingState(),
        [] => const EmptyState(
          icon: Icons.folder_outlined,
          title: Strings.noCasesTitle,
          message: Strings.noCasesMessage,
        ),
        _ => ListView.builder(
          padding: const EdgeInsets.all(Spacing.lg),
          itemCount: cases.length,
          itemBuilder: (context, i) => _CaseCard(cases[i]),
        ),
      },
      bottomNavigationBar: widget.footer,
    );
  }
}

class _CaseCard extends StatelessWidget {
  const _CaseCard(this.view);

  final CaseView view;

  @override
  Widget build(BuildContext context) {
    final bundle = view.session.bundle;
    final info = bundle.scenario.info;
    const muted = TextStyle(color: AppColors.textMuted);
    return ListenableBuilder(
      listenable: view.session,
      builder: (context, _) {
        final state = view.session.state;
        final game = state.game;
        final started = game != null && game.state.actionCount > 0;
        final chapter = started
            ? bundle.scenario.chapters[game.state.chapterId]
            : null;
        return Card(
          margin: const EdgeInsets.only(bottom: Spacing.lg),
          color: AppColors.surface,
          clipBehavior: Clip.antiAlias,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(Radii.lg),
            side: const BorderSide(color: AppColors.outline),
          ),
          child: DecoratedBox(
            // The one lamp.
            decoration: const BoxDecoration(
              gradient: RadialGradient(
                center: Alignment.topLeft,
                radius: 1.2,
                colors: [Color(0x33F2B65C), Color(0x00F2B65C)],
              ),
            ),
            child: Padding(
              padding: const EdgeInsets.all(Spacing.lg),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: Spacing.md,
                children: [
                  Semantics(
                    header: true,
                    child: ContentText(
                      bundle.text(info.titleKey),
                      style: TextStyles.display,
                    ),
                  ),
                  ContentText(bundle.text(info.summaryKey)),
                  Text(
                    Strings.minutes(info.estimatedMinutes),
                    style: TextStyles.small.merge(muted),
                  ),
                  if (chapter != null) ...[
                    const Divider(height: 1, color: AppColors.outline),
                    ContentText(
                      bundle.text(chapter.titleKey),
                      style: TextStyles.label.copyWith(
                        color: AppColors.turquoise,
                      ),
                    ),
                    ContentText(
                      '${Strings.goal}: ${bundle.text(chapter.goalKey)}',
                      style: TextStyles.small,
                    ),
                  ],
                  if (state is SessionRefused)
                    Text(
                      Strings.saveUnreadableTitle,
                      style: TextStyles.small.copyWith(color: AppColors.amber),
                    ),
                  if (state is SessionEnded)
                    Text(
                      Strings.caseEnded,
                      style: TextStyles.small.copyWith(color: AppColors.amber),
                    ),
                  FilledButton(
                    onPressed: state is SessionLoading
                        ? null
                        // Nothing done yet: say first how the game goes.
                        : state is SessionPlaying && !started
                        ? () => openIntro(context, view, start: true)
                        : () => openCase(context, view),
                    child: Text(switch (state) {
                      SessionLoading() => Strings.loading,
                      SessionPlaying() when !started => Strings.startCase,
                      SessionPlaying() => Strings.continueCase,
                      SessionRefused() ||
                      SessionEnded() ||
                      SessionHistoryFull() => Strings.openCase,
                    }),
                  ),
                  // On the card, so that there is always a case to explain.
                  TextButton.icon(
                    onPressed: () => openIntro(context, view),
                    icon: const Icon(Icons.help_outline),
                    label: const Text(Strings.help),
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}
