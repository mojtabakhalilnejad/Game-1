/// Answers to all five puzzle types, and hints, on the neutral fixture.
library;

import 'dart:convert';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'support.dart';

const report = SubmitAccusation({'f_one': 'op_a', 'f_two': 'op_b'});

/// The actions that reach each puzzle, a right answer and a wrong one.
const puzzles = <String, (List<GameAction>, GameAction, GameAction)>{
  'pz_code': (
    [...toHub, ChooseOption('opt_code')],
    SubmitCode('42'),
    SubmitCode('43'),
  ),
  'pz_order': (
    [...toHub, ChooseOption('opt_order')],
    SubmitOrder(['it_b', 'it_c', 'it_a']),
    SubmitOrder(['it_b', 'it_a', 'it_c']),
  ),
  'pz_contra': (
    [...toHub, ChooseOption('opt_contra')],
    SubmitEvidence('ev_two'),
    SubmitEvidence('ev_three'),
  ),
  'pz_image': (
    [...toHub, ChooseOption('opt_image')],
    SubmitRegion('rg_c'),
    SubmitRegion('rg_b'),
  ),
  // Any complete report is final; this one is all wrong.
  'pz_report': (
    toReport,
    report,
    SubmitAccusation({'f_one': 'op_b', 'f_two': 'op_a'}),
  ),
};

const malformed = <String, List<GameAction>>{
  'pz_order': [
    SubmitOrder([]),
    SubmitOrder(['it_b', 'it_c']),
    SubmitOrder(['it_b', 'it_c', 'it_a', 'it_a']),
    SubmitOrder(['it_b', 'it_b', 'it_a']),
    SubmitOrder(['it_b', 'it_c', 'it_z']),
    SubmitOrder(['it_b', 'it_c', '']),
  ],
  'pz_contra': [
    SubmitEvidence(''),
    SubmitEvidence('ev_none'),
    SubmitEvidence('EV_TWO'),
  ],
  'pz_image': [SubmitRegion(''), SubmitRegion('rg_z'), SubmitRegion('ev_one')],
  'pz_report': [
    SubmitAccusation({}),
    SubmitAccusation({'f_one': 'op_a'}),
    SubmitAccusation({'f_one': 'op_a', 'f_none': 'op_b'}),
    SubmitAccusation({'f_one': 'op_a', 'f_two': 'op_z'}),
    SubmitAccusation({'f_one': 'op_a', 'f_two': 'op_b', 'f_none': 'op_a'}),
  ],
};

void main() {
  final engine = engineFor(basicPackage());

  void refused(GameState state, GameAction action, Rejection expected) {
    final result = engine.reduce(state, action);
    expect(result.rejection, expected, reason: '${action.toJson()}');
    expect(result.state, same(state));
    expect(result.events, isEmpty);
  }

  group('answers', () {
    for (final MapEntry(key: id, value: (before, right, wrong))
        in puzzles.entries) {
      test('$id: malformed answers are refused', () {
        final state = play(engine, before).state;
        for (final action in malformed[id] ?? const <GameAction>[]) {
          refused(state, action, Rejection.invalidAnswer);
        }
      });

      test('$id: an answer after solving is refused', () {
        final state = play(engine, [...before, right]).state;
        expect(state.solvedPuzzles, contains(id));
        final expected = id == 'pz_report'
            ? Rejection.storyEnded
            : Rejection.wrongAction;
        refused(state, right, expected);
        refused(state, wrong, expected);
        refused(state, const RequestHint(), expected);
      });

      if (id == 'pz_report') continue;
      test('$id: repeated wrong answers change only the action count', () {
        final open = play(engine, before).state;
        var state = open;
        for (var i = 0; i < 50; i++) {
          final result = accept(engine, state, wrong);
          expect(result.events.single, isA<AnswerIncorrect>());
          state = result.state;
        }
        expect(state.toJson(), {
          ...open.toJson(),
          'actions': open.actionCount + 50,
        });
        expect(accept(engine, state, right).state.solvedPuzzles, [id]);
      });
    }
  });

  group('code answers', () {
    final vectors = readJson('test/fixtures/code_normalisation.json');
    List<Map<String, Object?>> cases(String key) =>
        (vectors[key]! as List<Object?>).cast();

    test('normalise as the shared vectors say', () {
      expect(vectors['max_code_points'], maxCodeAnswerLength);
      for (final v in cases('normalize')) {
        expect(
          normalizeCode(v['input']! as String, digits: v['digits']! as bool),
          v['expected'],
          reason: jsonEncode(v),
        );
      }
    });

    test('match as the shared vectors say', () {
      for (final v in cases('match')) {
        final package = basicPackage();
        final puzzle = entry(package, 'puzzles', 'pz_code');
        puzzle['solutions'] = v['solutions'];
        puzzle['normalize_digits'] = v['digits'];
        final e = engineFor(package);
        final open = play(e, puzzles['pz_code']!.$1);
        final result = accept(e, open.state, SubmitCode(v['input']! as String));
        expect(
          result.events.first,
          v['accepted']! as bool ? isA<PuzzleSolved>() : isA<AnswerIncorrect>(),
          reason: jsonEncode(v),
        );
      }
    });

    test('are bounded in code points', () {
      final state = play(engine, puzzles['pz_code']!.$1).state;
      // At the bound, even mostly padding, the answer is still read.
      final padded = '42'.padRight(maxCodeAnswerLength);
      expect(accept(engine, state, SubmitCode(padded)).state.solvedPuzzles, [
        'pz_code',
      ]);
      // Two UTF-16 units each, but one code point.
      final wide = '\u{1F600}' * maxCodeAnswerLength;
      expect(
        accept(engine, state, SubmitCode(wide)).events.single,
        isA<AnswerIncorrect>(),
      );
      refused(state, SubmitCode('$padded '), Rejection.invalidAnswer);
      refused(state, SubmitCode('4' * 1000000), Rejection.invalidAnswer);
    });

    test('a longer solution is not loadable', () {
      final package = basicPackage();
      entry(package, 'puzzles', 'pz_code')['solutions'] = [
        '4' * (maxCodeAnswerLength + 1),
      ];
      expect(() => engineFor(package), throwsA(isA<ScenarioException>()));
    });
  });

  group('hints', () {
    final before = puzzles['pz_code']!.$1;
    const hint = RequestHint();
    const keys = ['t.h1', 't.h2', 't.h3'];

    test('come in order, then are refused', () {
      var state = play(engine, before).state;
      expect(engine.revealedHints(state, 'pz_code'), isEmpty);
      for (var i = 0; i < keys.length; i++) {
        final result = accept(engine, state, hint);
        expect(result.events.single.toJson(), {
          'type': 'hint',
          'puzzle': 'pz_code',
          'number': i + 1,
          'text_key': keys[i],
        });
        expect(result.state.toJson(), {
          ...state.toJson(),
          'hints': {'pz_code': i + 1},
          'actions': state.actionCount + 1,
        });
        expect(result.state, isNot(state));
        state = result.state;
        expect(engine.revealedHints(state, 'pz_code'), keys.take(i + 1));
      }
      refused(state, hint, Rejection.noMoreHints);
      // Kept after solving, and counted per puzzle.
      final solved = accept(engine, state, const SubmitCode('42')).state;
      expect(engine.revealedHints(solved, 'pz_code'), keys);
      expect(engine.revealedHints(solved, 'pz_order'), isEmpty);
    });

    test('work on every puzzle type', () {
      for (final MapEntry(key: id, value: (before, _, _)) in puzzles.entries) {
        final state = accept(engine, play(engine, before).state, hint).state;
        expect(state.hintsUsed, {id: 1});
        expect(GameState.fromJson(jsonDecode('$state')), state);
      }
    });

    test('are refused away from a puzzle', () {
      refused(engine.start().state, hint, Rejection.wrongAction);
      refused(play(engine, toHub).state, hint, Rejection.wrongAction);
    });

    test('are refused on a solved puzzle node', () {
      final open = play(engine, before).state;
      final forged = GameState.fromJson({
        ...open.toJson(),
        'solved_puzzles': ['pz_code'],
      });
      refused(forged, hint, Rejection.incompatibleState);
    });

    test('state JSON is strict about counts', () {
      final good = engine.start().state.toJson();
      for (final bad in <Object?>[
        {...good}..remove('hints'),
        for (final hints in <Object?>[
          null,
          <Object?>[],
          {'pz_code': 0},
          {'pz_code': -1},
          {'pz_code': 1.5},
          {'pz_code': '1'},
        ])
          {...good, 'hints': hints},
      ]) {
        expect(() => GameState.fromJson(bad), throwsFormatException);
      }
    });

    test('a state must fit the package', () {
      final state = play(engine, before).state;
      for (final hints in [
        {'pz_none': 1},
        {'pz_code': 4},
      ]) {
        final other = GameState.fromJson({...state.toJson(), 'hints': hints});
        refused(other, hint, Rejection.incompatibleState);
        refused(other, const SubmitCode('42'), Rejection.incompatibleState);
        expect(engine.revealedHints(other, 'pz_code'), isEmpty);
      }
    });

    test('the action survives JSON', () {
      expect(GameAction.fromJson(hint.toJson()), isA<RequestHint>());
      expect(
        () => GameAction.fromJson({'type': 'hint', 'puzzle': 'pz_code'}),
        throwsFormatException,
      );
    });
  });
}
