/// The notebook: what was found, the timeline and the people met. It holds
/// only what the engine recorded; there are no notes of the player's own.
library;

import 'package:detective_engine/detective_engine.dart';
import 'package:material_ui/material_ui.dart';

import '../components/avatar.dart';
import '../components/notebook.dart';
import '../components/states.dart';
import '../content_text.dart';
import '../session/case_bundle.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'case_view.dart';
import 'evidence.dart';

/// Who has sent a message or made a call, in the order they first did. A
/// character the story only mentions is not listed: nothing in a package says
/// when one becomes known, and this cannot give anyone away early.
List<String> peopleMet(Scenario scenario, Playthrough game) => {
  for (final step in game.history)
    for (final event in step.events)
      if (event case MessageShown(:final from) || CallReceived(:final from))
        if (!(scenario.characters[from]?.isPlayer ?? false)) from,
}.toList();

/// The player's answers to the solved puzzles that claim something: which
/// evidence contradicts a statement, which place differs, the final report.
/// An opened lock and a sorted order show as a clue and in the timeline.
List<({String text, String source})> conclusions(
  CaseBundle bundle,
  Playthrough game,
) {
  final found = <({String text, String source})>[];
  for (final step in game.history) {
    for (final event in step.events.whereType<PuzzleSolved>()) {
      final puzzle = bundle.scenario.puzzles[event.puzzleId];
      switch ((puzzle, step.action)) {
        case (final ContradictionPuzzle p, SubmitEvidence(:final evidenceId)):
          found.add((
            text: Strings.doesNotFit(
              bundle.text(bundle.scenario.evidence[evidenceId]?.titleKey),
              bundle.text(p.statementKey),
            ),
            source: bundle.characterName(p.character),
          ));
        case (final ImageComparePuzzle p, SubmitRegion(:final regionId)):
          final region = p.regions.where((r) => r.id == regionId).firstOrNull;
          found.add((
            text: bundle.text(region?.labelKey),
            source: bundle.text(p.promptKey),
          ));
        case (final AccusationPuzzle p, SubmitAccusation(:final answers)):
          for (final field in p.fields) {
            final option = field.options
                .where((o) => o.id == answers[field.id])
                .firstOrNull;
            found.add((
              text: bundle.text(option?.labelKey),
              source: bundle.text(field.promptKey),
            ));
          }
        default:
          break;
      }
    }
  }
  return found;
}

class Notebook extends StatelessWidget {
  const Notebook({super.key, required this.view});

  final CaseView view;

  @override
  Widget build(BuildContext context) {
    final game = view.session.state.game;
    if (game == null) return const SizedBox.shrink();
    return DefaultTabController(
      length: 3,
      animationDuration: MediaQuery.disableAnimationsOf(context)
          ? Duration.zero
          : null,
      child: Column(
        children: [
          const TabBar(
            isScrollable: true,
            tabAlignment: TabAlignment.center,
            tabs: [
              Tab(text: Strings.tabFindings),
              Tab(text: Strings.tabTimeline),
              Tab(text: Strings.tabPeople),
            ],
          ),
          Expanded(
            child: TabBarView(
              children: [_findings(game), _timeline(game), _people(game)],
            ),
          ),
        ],
      ),
    );
  }

  Widget _findings(Playthrough game) {
    final bundle = view.session.bundle;
    final chapter = bundle.scenario.chapters[game.state.chapterId];
    final clues = game.state.evidence;
    final answers = conclusions(bundle, game);
    Widget heading(String text) => Padding(
      padding: const EdgeInsets.only(top: Spacing.lg, bottom: Spacing.sm),
      child: Semantics(
        header: true,
        child: Text(text, style: TextStyles.title),
      ),
    );
    Widget none(String text) => Text(
      text,
      style: TextStyles.small.copyWith(color: AppColors.textMuted),
    );
    const gap = EdgeInsets.only(bottom: Spacing.sm);
    final items = <Widget>[
      MergeSemantics(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              Strings.currentGoal,
              style: TextStyles.label.copyWith(color: AppColors.amber),
            ),
            ContentText(bundle.text(chapter?.goalKey)),
          ],
        ),
      ),
      heading(Strings.cluesHeading),
      if (clues.isEmpty) none(Strings.noCluesMessage),
      for (final id in clues)
        Padding(
          padding: gap,
          child: NotebookEntry.clue(
            text: bundle.text(bundle.scenario.evidence[id]?.titleKey),
            source: evidenceKindLabel(bundle.scenario.evidence[id]?.kind),
          ),
        ),
      heading(Strings.conclusionsHeading),
      if (answers.isEmpty) none(Strings.noConclusions),
      for (final answer in answers)
        Padding(
          padding: gap,
          child: NotebookEntry.conclusion(
            text: answer.text,
            source: answer.source,
          ),
        ),
    ];
    return ListView.builder(
      padding: const EdgeInsets.all(Spacing.lg),
      itemCount: items.length,
      itemBuilder: (_, i) => items[i],
    );
  }

  Widget _timeline(Playthrough game) {
    final bundle = view.session.bundle;
    final revealed = game.state.timeline.toSet();
    final entries = [
      for (final entry in bundle.scenario.timeline.values)
        if (revealed.contains(entry.id)) entry,
    ]..sort((a, b) => a.order.compareTo(b.order));
    if (entries.isEmpty) {
      return const EmptyState(
        icon: Icons.timeline,
        title: Strings.noTimelineTitle,
        message: Strings.noTimelineMessage,
      );
    }
    return ListView.builder(
      padding: const EdgeInsets.all(Spacing.lg),
      itemCount: entries.length,
      itemBuilder: (_, i) => TimelineItem(
        time: bundle.text(entries[i].timeKey),
        title: bundle.text(entries[i].textKey),
        isFirst: i == 0,
        isLast: i == entries.length - 1,
      ),
    );
  }

  Widget _people(Playthrough game) {
    final bundle = view.session.bundle;
    final people = peopleMet(bundle.scenario, game);
    if (people.isEmpty) {
      return const EmptyState(
        icon: Icons.people_outline,
        title: Strings.noPeopleTitle,
        message: Strings.noPeopleMessage,
      );
    }
    return ListView.builder(
      padding: const EdgeInsets.all(Spacing.lg),
      itemCount: people.length,
      itemBuilder: (_, i) {
        final character = bundle.scenario.characters[people[i]];
        final name = bundle.characterName(people[i]);
        return Padding(
          padding: const EdgeInsets.only(bottom: Spacing.sm),
          child: MergeSemantics(
            child: Container(
              padding: const EdgeInsets.all(Spacing.md),
              decoration: BoxDecoration(
                color: AppColors.surface,
                borderRadius: BorderRadius.circular(Radii.md),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Avatar(name: name),
                  const SizedBox(width: Spacing.md),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        ContentText(name, style: TextStyles.label),
                        ContentText(
                          bundle.text(character?.roleKey),
                          style: TextStyles.small.copyWith(
                            color: AppColors.turquoise,
                          ),
                        ),
                        if (character?.bioKey case final bio?)
                          ContentText(
                            bundle.text(bio),
                            style: TextStyles.small,
                          ),
                      ],
                    ),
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
