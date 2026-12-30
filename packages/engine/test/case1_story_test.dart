/// Acceptance criteria of case 1 itself. Unlike `case1_test.dart` this names
/// ids of the story, which published cases never rename.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/src/reachability.dart';
import 'package:test/test.dart';

import 'case1_support.dart';
import 'save_support.dart';
import 'support.dart';

/// Saves written with earlier case packages, by where they rest: soft replies
/// to both suspects, then the right or a wrong report. 0.3.1 is from commit
/// c3f4fb8; 0.4.0, from engine 0.1.0, is from commit 2bdc281.
const oldSaves = {
  '0.3.1': {
    'start': 'c1_01',
    'before_talks': 'hub',
    'sina_talking': 'p_11',
    'kiumars_talking': 'p_16b',
    'after_talks': 'p_17',
    'before_accusation': 'g_acc',
    'end_truth': 'e_tend',
    'end_partial': 'e_pend',
  },
  '0.4.0': {
    'mid_game': 'p_sina_laleh',
    'before_accusation': 'g_acc',
    'end': 'e_tend',
  },
};

const sinaLines = {'p_sina_laleh'};
const kiumarsLines = {'p_k_soft', 'p_k_name', 'p_k_name2'};
const explanation = {'e_l1', 'e_l2', 'e_l3', 'e_l4', 'e_l5', 'e_l6'};

void main() {
  final engine = Engine(
    parseScenario(
      File('$repositoryRoot/$caseDirectory/case.json').readAsStringSync(),
    ),
  );
  final accusation = engine.scenario.puzzles.values
      .whereType<AccusationPuzzle>()
      .single;
  final right = {for (final f in accusation.fields) f.id: f.solution};
  String other(AccusationField f) =>
      f.options.firstWhere((o) => o.id != f.solution).id;

  /// Plays [game] until [until] or an ending: on a choice the option in
  /// [picks], else the first open one; [report] at the accusation.
  Playthrough play(
    Playthrough game, {
    Map<String, String> picks = const {},
    Map<String, String>? report,
    String? until,
  }) {
    var current = game;
    while (current.state.nodeId != until) {
      final state = current.state;
      if (engine.scenario.nodes[state.nodeId] is EndingNode) break;
      final actions = actionsFrom(engine, state);
      final action = switch (actions.first) {
        ChooseOption() => ChooseOption(
          picks[state.nodeId] ?? (actions.first as ChooseOption).optionId,
        ),
        SubmitAccusation() => SubmitAccusation(report ?? right),
        final only => only,
      };
      current = advance(current, action);
    }
    return current;
  }

  Set<String> shown(Playthrough game) => {
    for (final step in game.history)
      for (final event in step.events.whereType<MessageShown>()) event.nodeId,
  };

  test('only the soft reply to a suspect brings the extra lines', () {
    for (final sina in [true, false]) {
      for (final kiumars in [true, false]) {
        final game = play(
          Playthrough.start(engine),
          picks: {
            'p_ch2': sina ? 'o_p_soft' : 'o_p_hard',
            'p_ch3': kiumars ? 'o_p_k_soft' : 'o_p_k_hard',
          },
          until: 'p_ch4',
        );
        expect(shown(game).intersection({...sinaLines, ...kiumarsLines}), {
          if (sina) ...sinaLines,
          if (kiumars) ...kiumarsLines,
        }, reason: 'sina soft $sina, kiumars soft $kiumars');
      }
    }
  });

  test(
    'the name is a motive only with a clue to it, and changes no ending',
    () {
      for (final note in [true, false]) {
        for (final line in [true, false]) {
          final asked = play(
            Playthrough.start(engine),
            picks: {
              'p_ch3': line ? 'o_p_k_soft' : 'o_p_k_hard',
              'a_ch1': note ? 'o_a_kind' : 'o_a_hard',
              'a_ch2': note ? 'o_a_work' : 'o_a_thief',
              'a_ch3': note ? 'o_a_listen' : 'o_a_dry',
            },
            until: 'g_why_ch',
          );
          final why = 'note $note, line $line';
          expect(asked.state.evidence.contains('ev_backing_note'), note);
          expect(asked.state.visited.contains('p_k_name'), line);
          final offered = [
            for (final o in engine.availableOptions(asked.state)) o.id,
          ];
          expect(offered, [
            if (note || line) 'o_why_name',
            'o_why_money',
            'o_why_grudge',
            'o_why_unsure',
          ], reason: why);
          final reports = [
            right,
            {
              for (final f in accusation.fields)
                f.id: f == accusation.fields.first ? f.solution : other(f),
            },
            {for (final f in accusation.fields) f.id: other(f)},
          ];
          final endings = [<String>{}, <String>{}, <String>{}];
          for (final motive in offered) {
            final answered = advance(asked, ChooseOption(motive));
            expect(
              answered.state.flags['motive_name'],
              motive == 'o_why_name',
              reason: '$why, $motive',
            );
            for (var i = 0; i < reports.length; i++) {
              endings[i].add(play(answered, report: reports[i]).state.nodeId);
            }
          }
          expect(endings, [
            {'e_tend'},
            {'e_pend'},
            {'e_wend'},
          ], reason: why);
        }
      }
    },
  );

  test('every route to the truth passes the explanation, no other does', () {
    final found = <(String, bool)>{};
    routesToEndings(
      engine,
      track: explanation,
      atEnd: (ending, state) {
        final note = state.evidence.contains('ev_backing_note');
        found.add((ending, note));
        expect(
          state.visited.toSet().intersection(explanation),
          ending == 'end_truth' ? explanation : isEmpty,
          reason: '$ending, note $note',
        );
      },
    );
    expect(found, {
      for (final ending in engine.scenario.endings.keys)
        for (final note in [true, false]) (ending, note),
    });
  });

  group('an old save loads and can still be finished:', () {
    for (final (version, name, node) in [
      for (final MapEntry(key: version, value: saves) in oldSaves.entries)
        for (final MapEntry(key: name, value: node) in saves.entries)
          (version, name, node),
    ]) {
      test('$version $name', () {
        final bytes = File('test/fixtures/saves/case1_$version/$name.json')
            .readAsBytesSync();
        final old = bodyOf(bytes);
        final oldState = old['state']! as Map<String, Object?>;
        expect(old['case_version'], version);
        expect(oldState['node'], node);

        final result = codec.restore(bytes, engine.scenario);
        expect(restored(result).nodeId, node);
        final loaded = (result as Restored).playthrough;
        // Nothing is reset: only the version and the new flag differ.
        expect(loaded.state.toJson(), {
          ...oldState,
          'case_version': engine.scenario.info.version,
          'flags': {
            'motive_name': false,
            ...oldState['flags']! as Map<String, Object?>,
          },
        });
        final kept = jsonEncode((old['journal']! as Map)['steps']);
        expect(jsonEncode(loaded.journalJson()['steps']), kept);
        expect(searchEnding(engine, loaded.state), EndingSearch.reachable);

        final end = play(loaded);
        expect(end.state.nodeId, name == 'end_partial' ? 'e_pend' : 'e_tend');
        expect(
          jsonEncode(end.journalJson()['steps'])
              .startsWith(kept.substring(0, kept.length - 1)),
          isTrue,
        );
        // Part of it was played on another version, so it gets no score.
        expect(
          scoreOf(end),
          isA<NotScored>().having(
            (s) => s.reason,
            'reason',
            NoScore.versionsChanged,
          ),
        );
        // Saved again by the new version, it still loads.
        expect(
          restored(codec.restore(codec.encode(end), engine.scenario)),
          end.state,
        );
      });
    }
  });

  test('the score of four runs', () {
    final hard = {
      'p_ch2': 'o_p_hard',
      'p_ch3': 'o_p_k_hard',
      'a_ch1': 'o_a_hard',
      'a_ch2': 'o_a_thief',
      'a_ch3': 'o_a_dry',
      'g_why_ch': 'o_why_money',
    };
    final who = accusation.fields.first;
    final onlyWho = {
      for (final f in accusation.fields) f.id: f == who ? f.solution : other(f),
    };
    final nothing = {for (final f in accusation.fields) f.id: other(f)};

    /// Plays on, after [wrong] wrong answers at each puzzle node named.
    Playthrough run({
      Map<String, String> picks = const {},
      Map<String, String>? report,
      Map<String, int> wrong = const {},
    }) {
      var game = Playthrough.start(engine);
      for (final MapEntry(key: at, value: count) in wrong.entries) {
        game = play(game, picks: picks, report: report, until: at);
        final node = engine.scenario.nodes[at]! as PuzzleNode;
        final miss = switch (engine.scenario.puzzles[node.puzzle]!) {
          CodePuzzle() => const SubmitCode('0000'),
          OrderPuzzle(:final solution) => SubmitOrder([...solution.reversed]),
          ContradictionPuzzle(:final solution) => SubmitEvidence(
            engine
                .availableEvidence(game.state)
                .firstWhere((e) => e != solution),
          ),
          ImageComparePuzzle(:final regions, :final solution) => SubmitRegion(
            regions.firstWhere((r) => r.id != solution).id,
          ),
          AccusationPuzzle() => throw StateError('no wrong report'),
        };
        for (var i = 0; i < count; i++) {
          game = advance(game, miss);
        }
      }
      return play(game, picks: picks, report: report);
    }

    void expectScore(Playthrough game, String ending, List<int> sections) {
      expect(game.state.nodeId, ending);
      final score = scoreOf(game) as Scored;
      expect([for (final s in score.sections) s.points], sections);
      expect([for (final s in score.sections) s.max], [25, 25, 25, 25]);
      expect(score.total, sections.fold(0, (a, b) => a + b));
    }

    // Everything found, nothing wrong: 100.
    expectScore(run(), 'e_tend', [25, 25, 25, 25]);
    // The truth without the extra lines or the note: 75.
    expectScore(run(picks: hard), 'e_tend', [10, 25, 25, 15]);
    // Only the culprit right, two misses on the lock and one on the order: 63.
    expectScore(
      run(
        picks: {...hard, 'p_ch2': 'o_p_soft'},
        report: onlyWho,
        wrong: {'p_lock': 2, 'p_time': 1},
      ),
      'e_pend',
      [15, 23, 25, 0],
    );
    // A wrong report and two misses on every puzzle: 27.
    expectScore(
      run(
        picks: hard,
        report: nothing,
        wrong: {'p_lock': 2, 'p_time': 2, 'r_alibi': 2, 'r_compare': 2},
      ),
      'e_wend',
      [10, 17, 0, 0],
    );
  });
}
