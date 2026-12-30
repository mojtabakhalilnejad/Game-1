/// The player's own record (ADR 0003): nickname, best scores and past runs.
/// Only what is on this phone; no rank and no other players.
library;

import 'dart:async';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:material_ui/material_ui.dart';

import 'components/app_bars.dart';
import 'components/notices.dart';
import 'components/states.dart';
import 'content_text.dart';
import 'display_text.dart';
import 'play/case_view.dart' show isOnTop;
import 'session/game_session.dart';
import 'session/player_profile.dart';
import 'strings.dart';
import 'theme/theme.dart';

class ProfileScreen extends StatefulWidget {
  const ProfileScreen({
    super.key,
    required this.profile,
    required this.sessions,
  });

  final PlayerProfile profile;

  /// Of the installed cases: their texts name what the results hold.
  final List<GameSession> sessions;

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  ProfileView? _view;
  final _nickname = TextEditingController();

  /// The nickname last read, so that a reload keeps what is being typed.
  String _stored = '';
  String? _nicknameError;
  bool _busy = false;
  int _loads = 0;

  late final Listenable _sessions = Listenable.merge(widget.sessions);

  @override
  void initState() {
    super.initState();
    // A case may still be opening, and record its finished run then.
    _sessions.addListener(_reload);
    _reload();
  }

  @override
  void dispose() {
    _sessions.removeListener(_reload);
    _nickname.dispose();
    super.dispose();
  }

  void _reload() => unawaited(_load());

  Future<void> _load() async {
    final load = ++_loads;
    await Future.wait([for (final session in widget.sessions) session.saved]);
    final view = await widget.profile.read();
    if (!mounted || load != _loads) return;
    setState(() {
      _view = view;
      final stored = view.nickname ?? '';
      if (stored != _stored) _nickname.text = _stored = stored;
    });
  }

  void _say(String message) => ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(message)));

  Future<void> _saveNickname() async {
    if (_busy) return;
    _busy = true;
    final text = _nickname.text;
    final result = await widget.profile.setNickname(text);
    _busy = false;
    if (!mounted) return;
    setState(
      () => _nicknameError = result == NicknameResult.invalid
          ? Strings.nicknameInvalid
          : null,
    );
    if (result == NicknameResult.failed) _say(Strings.nicknameFailed);
    if (result != NicknameResult.saved) return;
    // Show what was stored, which is trimmed.
    _stored = text;
    await _load();
    if (!mounted) return;
    _say(_stored.isEmpty ? Strings.nicknameRemoved : Strings.nicknameSaved);
  }

  Future<void> _delete() async {
    if (_busy) return;
    _busy = true;
    final yes = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (context) {
        // A second tap must not pop this screen as well.
        void answer(bool yes) {
          if (isOnTop(context)) Navigator.pop(context, yes);
        }

        return NoticeDialog(
          title: Strings.deleteQuestion,
          message: Strings.deleteExplain,
          actions: [
            NoticeAction(Strings.cancel, () => answer(false), primary: true),
            NoticeAction(Strings.delete, () => answer(true)),
          ],
        );
      },
    );
    if (yes != true || !mounted) {
      _busy = false;
      return;
    }
    final done = await widget.profile.delete();
    _busy = false;
    if (!mounted) return;
    if (done) {
      _nickname.clear();
      _stored = '';
      _nicknameError = null;
    }
    await _load();
    if (mounted) _say(done ? Strings.deleted : Strings.deleteFailed);
  }

  @override
  Widget build(BuildContext context) {
    final view = _view;
    final items = view == null ? null : _items(view);
    return Scaffold(
      appBar: const GameAppBar(title: Strings.profileTitle),
      body: items == null
          ? const LoadingState()
          : SafeArea(
              child: ListView.builder(
                padding: const EdgeInsets.all(Spacing.lg),
                itemCount: items.length,
                itemBuilder: (context, i) => Padding(
                  padding: const EdgeInsets.only(bottom: Spacing.lg),
                  child: items[i],
                ),
              ),
            ),
    );
  }

  List<Widget> _items(ProfileView view) {
    final muted = TextStyles.small.copyWith(color: AppColors.textMuted);
    final local = Text(Strings.onThisPhone, style: muted);
    if (view.problem case final problem?) {
      return [
        InlineNotice(
          icon: Icons.error_outline,
          message: problem == SaveProblem.newerSaveFormat
              ? Strings.profileNewer
              : Strings.profileUnreadable,
          actions: [NoticeAction(Strings.retry, _reload)],
        ),
        local,
      ];
    }
    final record = widget.profile.record(view);
    return [
      local,
      if (view.profileLost)
        const InlineNotice(
          icon: Icons.warning_amber,
          message: Strings.profileLost,
        ),
      if (view.resultsLost)
        const InlineNotice(
          icon: Icons.warning_amber,
          message: Strings.resultsLost,
        ),
      _nicknameField(muted),
      // "Nothing yet" would be wrong next to "results lost".
      if (record.history.isEmpty && !view.resultsLost) ...[
        const _Heading(Strings.noResultsTitle),
        Text(Strings.noResultsMessage, style: muted),
      ] else if (record.history.isNotEmpty) ...[
        const _Heading(Strings.bestHeading),
        for (final session in widget.sessions)
          if (session.bundle.scenario.scoring != null &&
              record.history.any(
                (r) => r.caseId == session.bundle.scenario.info.id,
              ))
            _Best(session, record.best[session.bundle.scenario.info.id]),
        ..._totals(record),
        const _Heading(Strings.historyHeading),
        for (final result in record.history.reversed)
          _Run(this, record, result),
      ],
      if (view.createdAt != null)
        OutlinedButton.icon(
          onPressed: _delete,
          icon: const Icon(Icons.delete_outline),
          label: const Text(Strings.deleteProfile),
        ),
    ];
  }

  /// With one case the sum and mean say nothing that the best does not.
  List<Widget> _totals(PersonalRecord record) {
    if (record.best.isEmpty ||
        (record.rubrics.length < 2 && record.best.length < 2)) {
      return const [];
    }
    return [
      Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(Strings.totalOfBests(record.total), style: TextStyles.label),
          Text(switch (record.average) {
            null => Strings.averageLater(PersonalRecord.casesForAverage),
            final average => Strings.averageOfBests(average),
          }, style: TextStyles.small),
        ],
      ),
    ];
  }

  Widget _nicknameField(TextStyle muted) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: Spacing.sm,
    children: [
      const _Heading(Strings.nickname),
      Text(Strings.nicknameHint, style: muted),
      // The heading above is the visible label; this one is for TalkBack.
      Semantics(
        label: Strings.nickname,
        child: ValueListenableBuilder(
          valueListenable: _nickname,
          builder: (context, value, _) => TextField(
            controller: _nickname,
            maxLength: maxNicknameLength,
            textDirection: startsLeftToRight(value.text)
                ? TextDirection.ltr
                : TextDirection.rtl,
            textAlign: startsLeftToRight(value.text)
                ? TextAlign.end
                : TextAlign.start,
            textInputAction: TextInputAction.done,
            onSubmitted: (_) => unawaited(_saveNickname()),
            decoration: InputDecoration(
              errorText: _nicknameError,
              errorMaxLines: 4,
            ),
            buildCounter:
                (
                  context, {
                  required currentLength,
                  required isFocused,
                  required maxLength,
                }) => Text(
                  Strings.characterCount(currentLength, maxLength!),
                  style: TextStyles.caption,
                ),
          ),
        ),
      ),
      Align(
        alignment: AlignmentDirectional.centerEnd,
        child: FilledButton(
          onPressed: () => unawaited(_saveNickname()),
          child: const Text(Strings.saveNickname),
        ),
      ),
    ],
  );

  GameSession? _sessionOf(String caseId) => widget.sessions
      .where((s) => s.bundle.scenario.info.id == caseId)
      .firstOrNull;
}

class _Heading extends StatelessWidget {
  const _Heading(this.text);

  final String text;

  @override
  Widget build(BuildContext context) =>
      Semantics(header: true, child: Text(text, style: TextStyles.title));
}

class _Box extends StatelessWidget {
  const _Box({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: AppColors.surface,
      borderRadius: BorderRadius.circular(Radii.md),
      border: Border.all(color: AppColors.outline),
    ),
    child: Padding(
      padding: const EdgeInsets.all(Spacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: Spacing.sm,
        children: children,
      ),
    ),
  );
}

/// The best counted run of one case, with its sections.
class _Best extends StatelessWidget {
  const _Best(this.session, this.best);

  final GameSession session;
  final RunResult? best;

  @override
  Widget build(BuildContext context) {
    final bundle = session.bundle;
    final best = this.best;
    return _Box(
      children: [
        ContentText(
          bundle.text(bundle.scenario.info.titleKey),
          style: TextStyles.label,
        ),
        if (best == null)
          const Text(Strings.noBest, style: TextStyles.small)
        else ...[
          Text(
            Strings.outOf(best.total!, scoreTotal),
            style: TextStyles.display.copyWith(color: AppColors.amber),
          ),
          // The same rubric as now, so its ids are the package's.
          for (final section in best.sections)
            MergeSemantics(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: Spacing.xs,
                children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    spacing: Spacing.sm,
                    children: [
                      Expanded(
                        child: ContentText(
                          bundle.text(
                            bundle.scenario.scoring!.sections
                                .where((s) => s.id == section.id)
                                .firstOrNull
                                ?.titleKey,
                          ),
                          style: TextStyles.small,
                        ),
                      ),
                      Text(
                        Strings.outOf(section.points, section.max),
                        style: TextStyles.small,
                      ),
                    ],
                  ),
                  ExcludeSemantics(
                    child: LinearProgressIndicator(
                      value: section.max == 0
                          ? 0
                          : section.points / section.max,
                      minHeight: Spacing.sm,
                      color: AppColors.amber,
                      backgroundColor: AppColors.ink,
                      borderRadius: BorderRadius.circular(Radii.sm),
                    ),
                  ),
                ],
              ),
            ),
          if (best.hintPoints > 0)
            Text(
              Strings.recordedHintDeduction(best.hintPoints),
              style: TextStyles.small,
            ),
        ],
      ],
    );
  }
}

/// One past run. It names the ending the player reached and nothing else of
/// the case.
class _Run extends StatelessWidget {
  const _Run(this.screen, this.record, this.result);

  final _ProfileScreenState screen;
  final PersonalRecord record;
  final RunResult result;

  @override
  Widget build(BuildContext context) {
    final bundle = screen._sessionOf(result.caseId)?.bundle;
    final scenario = bundle?.scenario;
    final title = bundle?.text(scenario!.info.titleKey);
    final ending = bundle?.text(scenario!.endings[result.endingId]?.titleKey);
    final muted = TextStyles.small.copyWith(color: AppColors.textMuted);
    final day = formatDay(result.finishedAt);
    return MergeSemantics(
      child: _Box(
        children: [
          ContentText(
            title ?? Strings.textUnavailable,
            style: TextStyles.label,
          ),
          ContentText(
            Strings.ending(ending ?? Strings.textUnavailable),
            style: TextStyles.small,
          ),
          if (result.notCounted case final reason?)
            Text(Strings.doesNotCount(reason), style: TextStyles.small)
          else ...[
            Text(
              Strings.score(result.total!, scoreTotal),
              style: TextStyles.label.copyWith(color: AppColors.amber),
            ),
            if (result.hintPoints > 0)
              Text(
                Strings.recordedHintDeduction(result.hintPoints),
                style: TextStyles.small,
              ),
            if (!record.isCurrent(result))
              const Text(Strings.olderRubric, style: TextStyles.small),
          ],
          Text(
            day == null ? Strings.unknownDay : Strings.finishedOn(day),
            style: muted,
          ),
          Text(Strings.caseVersion(result.caseVersion), style: muted),
        ],
      ),
    );
  }
}
