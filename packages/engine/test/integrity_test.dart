/// Regression tests: states that must not be used, evidence the player has not
/// collected, events a client cannot change and the integer range of flags.
library;

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'support.dart';

const toContra = <GameAction>[...toHub, ChooseOption('opt_contra')];
const toImage = <GameAction>[...toHub, ChooseOption('opt_image')];

void expectRefused(
  Engine engine,
  GameState state,
  GameAction action,
  Rejection rejection,
) {
  final result = engine.reduce(state, action);
  expect(result.rejection, rejection, reason: '${action.toJson()}');
  expect(result.state, same(state));
  expect(result.events, isEmpty);
}

/// The fixture without the effects that would collect [evidence] early.
Map<String, Object?> without(String evidence) {
  final package = basicPackage();
  for (final (collection, id, key) in [
    ('nodes', 'n_intro', 'effects'),
    ('nodes', 'n_call', 'effects'),
    ('puzzles', 'pz_code', 'on_solve'),
  ]) {
    (entry(package, collection, id)[key]! as List<Object?>).removeWhere(
      (e) => (e! as Map<String, Object?>)['add_evidence'] == evidence,
    );
  }
  return package;
}

void main() {
  final engine = engineFor(basicPackage());

  group('a state that does not fit the package', () {
    // No expectations here: this runs while the tests are being declared.
    final state = [...toHub, ...solveCode].fold(
      engine.start().state,
      (state, action) => engine.reduce(state, action).state,
    );
    final json = state.toJson();
    List<Object?> list(String key) => json[key]! as List<Object?>;
    List<Object?> twice(String key) => [...list(key), list(key).first];
    final flags = json['flags']! as Map<String, Object?>;

    final changes = <String, Map<String, Object?>>{
      'older case version': {'case_version': '0.9.0'},
      'newer patch version': {'case_version': '1.0.1'},
      'unknown chapter': {'chapter': 'ch_none'},
      'unknown evidence': {
        'evidence': [...list('evidence'), 'ev_none'],
      },
      'unknown timeline entry': {
        'timeline': ['tl_none'],
      },
      'unknown thread': {
        'threads': [...list('threads'), 'th_none'],
      },
      'unknown visited node': {
        'visited': [...list('visited'), 'n_none'],
      },
      'unknown solved puzzle': {
        'solved_puzzles': ['pz_none'],
      },
      for (final used in [
        'n_none/opt_code',
        'n_hub/opt_none',
        'n_intro/opt_code',
        'opt_code',
        'n_hub/opt_image', // not a `once` option
      ])
        'used option $used': {
          'used_options': [used],
        },
      for (final key in [
        'evidence',
        'timeline',
        'threads',
        'visited',
        'used_options',
        'solved_puzzles',
      ])
        'repeated $key': {key: twice(key)},
      'extra flag': {
        'flags': {...flags, 'fx_none': 1},
      },
      'missing flag': {
        'flags': {'fx_on': true},
      },
      'mistyped flag': {
        'flags': {...flags, 'fx_on': 1},
      },
      'flag out of range': {
        'flags': {...flags, 'fx_count': maxSafeInteger + 1},
      },
      'hints of an unknown puzzle': {
        'hints': {'pz_none': 1},
      },
      'more hints than the puzzle has': {
        'hints': {'pz_code': 4},
      },
      'resting on a branch': {'node': 'n_branch'},
      'negative action count': {'actions': -1},
    };

    changes.forEach((name, change) {
      test(name, () {
        final other = GameState.fromJson({...json, ...change});
        expectRefused(
          engine,
          other,
          const ChooseOption('opt_order'),
          Rejection.incompatibleState,
        );
        expect(engine.availableOptions(other), isEmpty);
        expect(engine.availableEvidence(other), isEmpty);
      });
    });

    test('the unchanged state is still accepted', () {
      accept(engine, GameState.fromJson(json), const ChooseOption('opt_order'));
    });
  });

  group('evidence not collected', () {
    test('a wrong candidate is refused, not answered', () {
      final open = play(engine, toContra).state;
      expect(open.evidence, isNot(contains('ev_three')));
      expect(engine.availableEvidence(open), ['ev_one', 'ev_two']);
      expect(
        () => engine.availableEvidence(open).add('ev_three'),
        throwsUnsupportedError,
      );
      expectRefused(
        engine,
        open,
        const SubmitEvidence('ev_three'),
        Rejection.evidenceNotCollected,
      );
    });

    test('nothing to submit outside an open contradiction', () {
      expect(engine.availableEvidence(play(engine, toHub).state), isEmpty);
      expect(engine.availableEvidence(play(engine, toImage).state), isEmpty);
    });

    test('a contradiction does not open without its solution', () {
      final package = basicPackage();
      entry(package, 'puzzles', 'pz_contra')['solution'] = 'ev_three';
      final other = engineFor(package);
      expectRefused(
        other,
        play(other, toHub).state,
        const ChooseOption('opt_contra'),
        Rejection.puzzleEvidenceMissing,
      );
    });

    test('a correct id cannot solve a puzzle without being collected', () {
      final open = play(engine, toContra).state;
      final state = GameState.fromJson({
        ...open.toJson(),
        'evidence': ['ev_one'],
      });
      expect(engine.availableEvidence(state), isEmpty);
      expectRefused(
        engine,
        state,
        const SubmitEvidence('ev_two'),
        Rejection.puzzleEvidenceMissing,
      );
    });

    test('an image comparison does not open without its images', () {
      final other = engineFor(without('ev_two'));
      expectRefused(
        other,
        play(other, toHub).state,
        const ChooseOption('opt_image'),
        Rejection.puzzleEvidenceMissing,
      );
    });

    test('an image comparison is not solved without its images', () {
      final open = play(engine, toImage).state;
      final state = GameState.fromJson({
        ...open.toJson(),
        'evidence': ['ev_one'],
      });
      expectRefused(
        engine,
        state,
        const SubmitRegion('rg_c'),
        Rejection.puzzleEvidenceMissing,
      );
    });

    test('no hint on a puzzle that could not open', () {
      final open = play(engine, toContra).state;
      final state = GameState.fromJson({
        ...open.toJson(),
        'evidence': ['ev_one'],
      });
      expectRefused(
        engine,
        state,
        const RequestHint(),
        Rejection.puzzleEvidenceMissing,
      );
    });

    test('a package that opens one at the start cannot start', () {
      final package = basicPackage();
      (package['case']! as Map<String, Object?>)['start_node'] = 'n_image';
      expect(
        () => engineFor(package),
        throwsA(
          isA<ScenarioException>().having(
            (e) => e.error,
            'error',
            ScenarioError.cannotStart,
          ),
        ),
      );
    });
  });

  test('a client cannot change what a later start() returns', () {
    final package = basicPackage();
    (package['case']! as Map<String, Object?>)['start_node'] = 'n_hub';
    entry(package, 'threads', 'th_locked')['initially_unlocked'] = true;
    final other = engineFor(package);
    final first = other.start();
    final before = '${first.events}';
    final offered = first.events.whereType<ChoiceOffered>().single;
    expect(() => offered.optionIds.clear(), throwsUnsupportedError);
    expect(
      () => (offered.toJson()['options']! as List<Object?>).add('x'),
      throwsUnsupportedError,
    );
    offered.toJson().clear();
    expect(() => first.events.clear(), throwsUnsupportedError);
    expect(() => first.state.flags.clear(), throwsUnsupportedError);
    expect(
      () => other.availableOptions(first.state).clear(),
      throwsUnsupportedError,
    );
    expect('${other.start().events}', before);
  });

  test('an event keeps its own copy of a list', () {
    final ids = ['a'];
    final event = ChoiceOffered('n', 't', ids);
    ids.add('b');
    expect(event.optionIds, ['a']);
  });

  group('add_to_flag stays in the safe integer range', () {
    for (final sign in [1, -1]) {
      test('sign $sign', () {
        final package = basicPackage();
        entry(package, 'flags', 'fx_count')['initial'] =
            sign * (maxSafeInteger - 1);
        // n_intro adds one; make it follow the sign.
        final effects = entry(package, 'nodes', 'n_intro')['effects']!;
        ((effects as List<Object?>).last! as Map<String, Object?>)['by'] = sign;
        entry(package, 'nodes', 'n_hub')['effects'] = [
          {'add_to_flag': 'fx_count', 'by': sign},
        ];
        final other = engineFor(package);
        expect(other.start().state.flags['fx_count'], sign * maxSafeInteger);
        expectRefused(
          other,
          play(other, const [Continue()]).state,
          const Continue(),
          Rejection.flagOutOfRange,
        );
      });
    }
  });
}
