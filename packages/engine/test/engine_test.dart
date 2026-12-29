import 'dart:convert';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'support.dart';

/// The fixture with one extra branch in front: does [condition] hold after
/// the fixture's first node?
bool holds(Map<String, Object?> condition) {
  final package = basicPackage();
  (package['nodes']! as List<Object?>).add({
    'id': 'n_probe',
    'type': 'branch',
    'cases': [
      {'when': condition, 'next': 'n_end_good'},
    ],
    'else': 'n_end_bad',
  });
  entry(package, 'nodes', 'n_intro')['next'] = 'n_probe';
  final engine = engineFor(package);
  return play(engine, const [Continue()]).state.nodeId == 'n_end_good';
}

void main() {
  final engine = engineFor(basicPackage());

  group('conditions', () {
    const yes = {'has_evidence': 'ev_one'};
    const no = {'has_evidence': 'ev_three'};
    final cases = <String, (Map<String, Object?>, bool)>{
      'has_evidence true': (yes, true),
      'has_evidence false': (no, false),
      'all true': (
        {
          'all': [yes, yes],
        },
        true,
      ),
      'all false': (
        {
          'all': [yes, no],
        },
        false,
      ),
      'any true': (
        {
          'any': [no, yes],
        },
        true,
      ),
      'any false': (
        {
          'any': [no, no],
        },
        false,
      ),
      'not true': ({'not': no}, true),
      'not false': ({'not': yes}, false),
      'flag eq int': ({'flag': 'fx_count', 'op': 'eq', 'value': 1}, true),
      'flag eq int no': ({'flag': 'fx_count', 'op': 'eq', 'value': 0}, false),
      'flag eq bool': ({'flag': 'fx_on', 'op': 'eq', 'value': false}, true),
      'flag eq bool no': ({'flag': 'fx_on', 'op': 'eq', 'value': true}, false),
      'flag gte': ({'flag': 'fx_count', 'op': 'gte', 'value': 1}, true),
      'flag gte no': ({'flag': 'fx_count', 'op': 'gte', 'value': 2}, false),
      'flag lte': ({'flag': 'fx_count', 'op': 'lte', 'value': 1}, true),
      'flag lte no': ({'flag': 'fx_count', 'op': 'lte', 'value': 0}, false),
      'visited': ({'visited': 'n_intro'}, true),
      'visited no': ({'visited': 'n_call'}, false),
      'visited itself': ({'visited': 'n_probe'}, true),
      'puzzle_solved no': ({'puzzle_solved': 'pz_code'}, false),
    };
    cases.forEach((name, c) {
      test(name, () => expect(holds(c.$1), c.$2));
    });

    test('puzzle_solved true after solving', () {
      final hub = play(engine, const [...toHub, ...solveCode, ...solveOrder]);
      expect(
        engine.availableOptions(hub.state).map((o) => o.id),
        isNot(contains('opt_done')),
      );
      final all = play(engine, toReport.sublist(0, toReport.length - 1));
      expect(
        engine.availableOptions(all.state).map((o) => o.id),
        contains('opt_done'),
      );
    });

    test('first matching branch case wins', () {
      final package = basicPackage();
      (entry(package, 'nodes', 'n_branch')['cases']! as List<Object?>).insert(
        0,
        {
          'when': {'has_evidence': 'ev_one'},
          'next': 'n_end_good',
        },
      );
      expect(play(engineFor(package), toReport).state.nodeId, 'n_end_good');
    });
  });

  group('effects', () {
    test('apply on entry and report only what is new', () {
      final first = engine.start();
      expect(first.state.evidence, ['ev_one']);
      expect(first.state.flags['fx_count'], 1);
      expect(first.events.whereType<EvidenceAdded>(), hasLength(1));

      final second = accept(engine, first.state, const Continue());
      expect(second.state.flags['fx_on'], isTrue);
      expect(second.state.unlockedThreads, ['th_open', 'th_locked']);
      expect(second.state.timeline, ['tl_one']);
      expect(second.state.chapterId, 'ch_two');
      expect(second.events.map((e) => e.toJson()['type']), [
        'evidence_added',
        'thread_unlocked',
        'timeline_revealed',
        'chapter',
        'call',
      ]);
    });

    test('set_flag replaces an integer', () {
      final package = basicPackage();
      entry(package, 'nodes', 'n_intro')['effects'] = [
        {'set_flag': 'fx_count', 'value': -7},
      ];
      expect(engineFor(package).start().state.flags['fx_count'], -7);
    });

    test('add_to_flag repeats on every entry', () {
      final package = basicPackage();
      entry(package, 'nodes', 'n_hub')['effects'] = [
        {'add_to_flag': 'fx_count', 'by': 10},
      ];
      final e = engineFor(package);
      expect(play(e, toHub).state.flags['fx_count'], 11);
      expect(
        play(e, const [...toHub, ...solveCode]).state.flags['fx_count'],
        22,
      );
    });

    test('option effects apply before the next node', () {
      final state = play(engine, const [...toHub, ...solveImage]).state;
      expect(state.flags['fx_count'], 2);
    });
  });

  group('puzzles', () {
    Engine at() => engine;

    test('on_solve applies once; a solved puzzle is skipped', () {
      final solved = play(at(), const [...toHub, ...solveImage]);
      final again = accept(
        engine,
        solved.state,
        const ChooseOption('opt_image'),
      );
      expect(again.state.nodeId, 'n_hub');
      expect(again.events.single, isA<ChoiceOffered>());
      expect(again.state.solvedPuzzles, ['pz_image']);

      final package = basicPackage();
      entry(package, 'puzzles', 'pz_image')['on_solve'] = [
        {'add_to_flag': 'fx_count', 'by': 100},
      ];
      final repeated = play(engineFor(package), const [
        ...toHub,
        ...solveImage,
        ChooseOption('opt_image'),
      ]);
      expect(repeated.state.flags['fx_count'], 103);
    });

    test('a once option disappears', () {
      final state = play(engine, const [...toHub, ...solveCode]).state;
      expect(state.usedOptions, ['n_hub/opt_code']);
      expect(
        engine.reduce(state, const ChooseOption('opt_code')).rejection,
        Rejection.optionNotAvailable,
      );
    });

    final wrong = <String, List<GameAction>>{
      'code': const [ChooseOption('opt_code'), SubmitCode('43')],
      'order': const [
        ChooseOption('opt_order'),
        SubmitOrder(['it_a', 'it_b', 'it_c']),
      ],
      'contradiction': const [
        ChooseOption('opt_contra'),
        SubmitEvidence('ev_one'),
      ],
      'image_compare': const [ChooseOption('opt_image'), SubmitRegion('rg_a')],
    };
    wrong.forEach((type, actions) {
      test('wrong $type answer keeps the puzzle open', () {
        final open = play(engine, [...toHub, actions.first]);
        final result = accept(engine, open.state, actions.last);
        expect(result.events.single, isA<AnswerIncorrect>());
        expect(result.state.nodeId, open.state.nodeId);
        expect(result.state.solvedPuzzles, isEmpty);
        expect(result.state.actionCount, open.state.actionCount + 1);
      });
    });

    test('code digits and surrounding space are normalised', () {
      final open = play(engine, const [...toHub, ChooseOption('opt_code')]);
      // Persian, Arabic and Latin 4 and 2.
      for (final text in [' 42 ', '\u06F4\u06F2', '\u0664\u0662', '\u06F42']) {
        final result = accept(engine, open.state, SubmitCode(text));
        expect(result.state.solvedPuzzles, ['pz_code'], reason: text);
      }
    });

    test('normalize_digits false compares digits exactly', () {
      final package = basicPackage();
      entry(package, 'puzzles', 'pz_code')['normalize_digits'] = false;
      final e = engineFor(package);
      final open = play(e, const [...toHub, ChooseOption('opt_code')]);
      expect(
        accept(e, open.state, const SubmitCode('\u06F4\u06F2')).events.single,
        isA<AnswerIncorrect>(),
      );
    });

    final outcomes = {
      ('op_a', 'op_b'): 'end_good',
      ('op_a', 'op_a'): 'end_bad',
      ('op_b', 'op_b'): 'end_bad',
    };
    outcomes.forEach((answers, ending) {
      test('accusation $answers leads to $ending', () {
        final open = play(engine, toReport);
        final result = accept(
          engine,
          open.state,
          SubmitAccusation({'f_one': answers.$1, 'f_two': answers.$2}),
        );
        expect(
          result.events.whereType<EndingReached>().single.endingId,
          ending,
        );
        expect(result.state.solvedPuzzles, contains('pz_report'));
        expect(result.state.evidence, contains('ev_three'));
      });
    });

    test('an accusation cannot be entered again', () {
      final package = basicPackage();
      (package['nodes']! as List<Object?>).add({
        'id': 'n_back',
        'type': 'branch',
        'cases': [
          {
            'when': {'puzzle_solved': 'pz_report'},
            'next': 'n_report',
          },
        ],
        'else': 'n_end_bad',
      });
      final outcome =
          (entry(package, 'puzzles', 'pz_report')['outcomes']! as List<Object?>)
                  .first!
              as Map<String, Object?>;
      outcome['next'] = 'n_back';
      final e = engineFor(package);
      final open = play(e, toReport);
      final result = e.reduce(
        open.state,
        const SubmitAccusation({'f_one': 'op_a', 'f_two': 'op_b'}),
      );
      expect(result.rejection, Rejection.accusationAlreadySubmitted);
      expect(result.state, same(open.state));
    });
  });

  group('illegal actions leave the state unchanged', () {
    void refused(
      List<GameAction> before,
      GameAction action,
      Rejection expected, [
      Engine? other,
    ]) {
      final e = other ?? engine;
      final state = play(e, before).state;
      final copy = jsonEncode(state.toJson());
      final result = e.reduce(state, action);
      expect(result.rejection, expected, reason: '${action.toJson()}');
      expect(result.state, same(state));
      expect(jsonEncode(result.state.toJson()), copy);
      expect(result.events, isEmpty);
    }

    test('wrong kind of action', () {
      refused(const [], const ChooseOption('opt_code'), Rejection.wrongAction);
      refused(const [], const SubmitCode('42'), Rejection.wrongAction);
      refused(
        const [Continue()],
        const SubmitRegion('rg_a'),
        Rejection.wrongAction,
      );
      refused(toHub, const Continue(), Rejection.wrongAction);
      refused(
        const [...toHub, ChooseOption('opt_code')],
        const SubmitRegion('rg_a'),
        Rejection.wrongAction,
      );
      refused(toReport, const Continue(), Rejection.wrongAction);
    });

    test('unknown or hidden option', () {
      refused(toHub, const ChooseOption('opt_none'), Rejection.unknownOption);
      refused(
        toHub,
        const ChooseOption('opt_done'),
        Rejection.optionNotAvailable,
      );
    });

    test('answers made of things not offered', () {
      const order = [...toHub, ChooseOption('opt_order')];
      for (final items in [
        <String>[],
        ['it_a', 'it_b'],
        ['it_a', 'it_a', 'it_b'],
        ['it_a', 'it_b', 'it_z'],
      ]) {
        refused(order, SubmitOrder(items), Rejection.invalidAnswer);
      }
      refused(
        const [...toHub, ChooseOption('opt_contra')],
        const SubmitEvidence('ev_none'),
        Rejection.invalidAnswer,
      );
      refused(
        const [...toHub, ChooseOption('opt_image')],
        const SubmitRegion('rg_z'),
        Rejection.invalidAnswer,
      );
      for (final answers in [
        <String, String>{},
        {'f_one': 'op_a'},
        {'f_one': 'op_a', 'f_two': 'op_z'},
        {'f_one': 'op_a', 'f_two': 'op_b', 'f_three': 'op_a'},
      ]) {
        refused(toReport, SubmitAccusation(answers), Rejection.invalidAnswer);
      }
    });

    test('after the ending', () {
      const done = [
        ...toReport,
        SubmitAccusation({'f_one': 'op_a', 'f_two': 'op_b'}),
      ];
      refused(done, const Continue(), Rejection.storyEnded);
      refused(
        done,
        const SubmitAccusation({'f_one': 'op_a', 'f_two': 'op_b'}),
        Rejection.storyEnded,
      );
    });

    test('writing to a locked thread', () {
      final package = basicPackage();
      entry(package, 'nodes', 'n_call').remove('effects');
      refused(
        const [Continue()],
        const Continue(),
        Rejection.threadLocked,
        engineFor(package),
      );
    });

    test('a state from another case or package shape', () {
      final state = engine.start().state;
      for (final change in <Map<String, Object>>[
        {'case_id': 'fx_elsewhere'},
        {'node': 'n_none'},
        {'node': 'n_branch'},
        {
          'flags': {'fx_count': 1},
        },
        {
          'flags': {'fx_count': true, 'fx_on': false},
        },
      ]) {
        final other = GameState.fromJson({...state.toJson(), ...change});
        final result = engine.reduce(other, const Continue());
        expect(
          result.rejection,
          Rejection.incompatibleState,
          reason: '$change',
        );
        expect(result.state, same(other));
      }
    });
  });

  group('automatic chains are bounded', () {
    Map<String, Object?> looping() {
      final package = basicPackage();
      (package['nodes']! as List<Object?>).add({
        'id': 'n_loop',
        'type': 'branch',
        'cases': [
          {
            'when': {'has_evidence': 'ev_one'},
            'next': 'n_loop',
          },
        ],
        'else': 'n_end_bad',
      });
      return package;
    }

    test('a loop after an action is refused', () {
      final package = looping();
      entry(package, 'nodes', 'n_intro')['next'] = 'n_loop';
      final e = engineFor(package);
      final result = e.reduce(e.start().state, const Continue());
      expect(result.rejection, Rejection.automaticChainTooLong);
      expect(result.state, e.start().state);
    });

    test('a loop at the start makes the package unloadable', () {
      final package = looping();
      (package['case']! as Map<String, Object?>)['start_node'] = 'n_loop';
      // ev_one is not collected yet, so lead the loop through the else side.
      entry(package, 'nodes', 'n_loop')['else'] = 'n_loop';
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

  group('state', () {
    test('same actions give equal states and events', () {
      final a = play(engine, toReport);
      final b = play(engineFor(basicPackage()), toReport);
      expect(a.state, b.state);
      expect(a.state.hashCode, b.state.hashCode);
      expect('${a.events}', '${b.events}');
      expect(a.state, isNot(engine.start().state));
    });

    test('survives a JSON round trip at every step', () {
      var state = engine.start().state;
      for (final action in toReport) {
        final restored = GameState.fromJson(
          jsonDecode(jsonEncode(state.toJson())),
        );
        expect(restored, state);
        final next = accept(engine, state, action).state;
        expect(accept(engine, restored, action).state, next);
        state = next;
      }
    });

    test('cannot be changed from outside', () {
      final state = engine.start().state;
      expect(() => state.evidence.add('ev_two'), throwsUnsupportedError);
      expect(() => state.flags['fx_count'] = 9, throwsUnsupportedError);
      expect(() => engine.start().events.clear(), throwsUnsupportedError);
    });

    test('refuses malformed JSON', () {
      final good = engine.start().state.toJson();
      for (final bad in <Object?>[
        null,
        [good],
        {...good, 'extra': 1},
        {...good}..remove('node'),
        {...good, 'actions': '1'},
        {
          ...good,
          'flags': {'fx_count': 'one'},
        },
      ]) {
        expect(() => GameState.fromJson(bad), throwsFormatException);
      }
    });

    test('actions survive a JSON round trip', () {
      const actions = [
        ...toReport,
        SubmitAccusation({'f_one': 'op_a'}),
      ];
      for (final action in actions) {
        final copy = GameAction.fromJson(
          jsonDecode(jsonEncode(action.toJson())),
        );
        expect(copy.runtimeType, action.runtimeType);
        expect(copy.toJson(), action.toJson());
      }
      for (final bad in <Object?>[
        'continue',
        {'type': 'jump'},
        {'type': 'choose'},
        {'type': 'continue', 'extra': 1},
      ]) {
        expect(() => GameAction.fromJson(bad), throwsFormatException);
      }
    });
  });
}
