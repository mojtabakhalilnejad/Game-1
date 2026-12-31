import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../access/case_access.dart';
import '../access/consent_ads.dart';
import 'case_library.dart';
import 'components/app_bars.dart';
import 'components/states.dart';
import 'content_text.dart';
import 'play/case_view.dart';
import 'play/puzzle_screen.dart';
import 'profile_screen.dart';
import 'session/game_session.dart';
import 'session/player_profile.dart';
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

class _HomeScreenState extends State<HomeScreen> with WidgetsBindingObserver {
  List<CaseView>? _cases;
  List<GameSession> _sessions = const [];
  bool _failed = false;

  /// What the last ad for each case came to, to say it on its card.
  final Map<String, WatchResult> _watched = {};

  CaseAccess? get _access => _sessions.firstOrNull?.access;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    unawaited(_load());
  }

  Future<void> _load() async {
    setState(() => _failed = false);
    try {
      final sessions = await widget.load();
      if (!mounted) return;
      setState(() {
        _sessions = sessions;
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

  /// The list is shown again: an unwritten unlock is tried once more.
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (ModalRoute.isCurrentOf(context) ?? true) _refresh();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _refresh();
  }

  void _refresh() {
    if (_access case final access?) unawaited(access.refresh());
  }

  Future<void> _watchAd(GameSession session) async {
    final id = session.bundle.scenario.info.id;
    if (!isOnTop(context) || session.access!.stateOf(id) is! CaseLocked) return;
    setState(() => _watched.remove(id));
    final result = await session.access!.watchAd(id);
    if (mounted) setState(() => _watched[id] = result);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    final access = _access;
    for (final view in _cases ?? const <CaseView>[]) {
      view.session.dispose();
    }
    access?.dispose();
    super.dispose();
  }

  void _openProfile(PlayerProfile profile) {
    if (!isOnTop(context)) return;
    unawaited(
      Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) => ProfileScreen(profile: profile, sessions: _sessions),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final cases = _cases;
    final profile = _sessions.firstOrNull?.profile;
    return Scaffold(
      appBar: GameAppBar(
        title: Strings.appTitle,
        actions: [
          if (profile != null)
            IconButton(
              tooltip: Strings.profileTitle,
              icon: const Icon(Icons.person_outline),
              onPressed: () => _openProfile(profile),
            ),
        ],
      ),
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
          itemBuilder: (context, i) => _CaseCard(
            cases[i],
            watched: _watched[cases[i].session.bundle.scenario.info.id],
            onWatchAd: () => _watchAd(cases[i].session),
            onRefresh: _refresh,
          ),
        ),
      },
      bottomNavigationBar: widget.footer,
    );
  }
}

class _CaseCard extends StatelessWidget {
  const _CaseCard(
    this.view, {
    required this.watched,
    required this.onWatchAd,
    required this.onRefresh,
  });

  final CaseView view;
  final WatchResult? watched;
  final VoidCallback onWatchAd;
  final VoidCallback onRefresh;

  @override
  Widget build(BuildContext context) {
    final bundle = view.session.bundle;
    final info = bundle.scenario.info;
    const muted = TextStyle(color: AppColors.textMuted);
    return ListenableBuilder(
      listenable: Listenable.merge([
        view.session,
        view.session.access,
        ConsentAds.asking,
      ]),
      builder: (context, _) {
        final access =
            view.session.access?.stateOf(info.id) ?? const CaseOpen();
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
                  if (access case CaseOpen(:final stored)) ...[
                    if (!stored)
                      _Line(Icons.info_outline, Strings.unlockNotStored)
                    else if (watched == WatchResult.unlocked)
                      _Line(Icons.lock_open, Strings.caseUnlocked),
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
                  ] else
                    ..._locked(access),
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  /// In place of the buttons of an open case.
  List<Widget> _locked(CaseAccessState access) {
    if (access case CaseProblem(:final problem)) {
      return [
        _Line(Icons.lock_outline, switch (problem) {
          AccessProblem.badRules => Strings.accessBadRules,
          AccessProblem.newerFormat => Strings.accessNewer,
          AccessProblem.unreadable => Strings.accessUnreadable,
        }),
        if (problem == AccessProblem.unreadable)
          OutlinedButton(
            onPressed: onRefresh,
            child: const Text(Strings.retry),
          ),
      ];
    }
    // While consent is asked, the card does not speak of an ad yet.
    final showing = access is CaseShowingAd && !ConsentAds.asking.value;
    // Said on every locked card, with no button that cannot work.
    if (!showing && (view.session.access?.restartNeeded ?? false)) {
      return const [
        _Line(Icons.lock_outline, Strings.caseLocked),
        _Line(Icons.restart_alt, Strings.adRestart),
      ];
    }
    final message = switch (watched) {
      _ when showing => null,
      WatchResult.dismissed => Strings.adDismissed,
      WatchResult.declined => Strings.adDeclined,
      WatchResult.unavailable => Strings.adUnavailable,
      WatchResult.failed => Strings.adFailed,
      _ => null,
    };
    return [
      const _Line(Icons.lock_outline, Strings.caseLocked),
      if (message != null) _Line(Icons.error_outline, message),
      FilledButton.icon(
        onPressed: showing ? null : onWatchAd,
        // Still, so there is nothing to reduce for reduced motion.
        icon: Icon(
          showing ? Icons.hourglass_top : Icons.smart_display_outlined,
        ),
        label: Text(showing ? Strings.adShowing : Strings.unlockWithAd),
      ),
      Text(
        Strings.unlockExplain,
        style: TextStyles.small.copyWith(color: AppColors.textMuted),
      ),
    ];
  }
}

/// An icon and a sentence; read out when it appears.
class _Line extends StatelessWidget {
  const _Line(this.icon, this.text);

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    container: true,
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: Spacing.sm,
      children: [
        Icon(icon, color: AppColors.amber),
        Expanded(child: Text(text, style: TextStyles.small)),
      ],
    ),
  );
}
