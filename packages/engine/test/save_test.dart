/// The pure half: encoding, strict decoding, restore checks and migrations.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/src/save.dart' show crc32;
import 'package:test/test.dart';

import 'support.dart';

const fixturePath = 'test/fixtures/saves/v1_basic.json';
const codec = SaveCodec();

/// Writes [body] the way the codec does, with a matching checksum.
List<int> sign(Map<String, Object?> body) => utf8.encode(
  jsonEncode({
    ...body,
    'crc32': crc32(utf8.encode(jsonEncode(body)))
        .toRadixString(16)
        .padLeft(8, '0'),
  }),
);

Map<String, Object?> bodyOf(List<int> bytes) =>
    (jsonDecode(utf8.decode(bytes)) as Map<String, Object?>)..remove('crc32');

Playthrough played(Engine engine, List<GameAction> actions) =>
    actions.fold(Playthrough.start(engine), advance);

/// A save of [playthrough] with its state changed, signed again like a careful
/// hand edit.
List<int> edited(
  Playthrough playthrough,
  void Function(Map<String, Object?> state) change,
) {
  final body = bodyOf(codec.encode(playthrough));
  final json = body['state']! as Map<String, Object?>;
  change(json);
  body['case_id'] = json['case_id'];
  body['case_version'] = json['case_version'];
  return sign(body);
}

GameState restored(RestoreResult result) {
  expect(result, isA<Restored>(), reason: '$result');
  return (result as Restored).state;
}

void expectRefused(RestoreResult result, SaveProblem problem, [String? why]) {
  expect(result, isA<RestoreRefused>(), reason: why);
  expect((result as RestoreRefused).problem, problem, reason: '$result $why');
}

Scenario versioned(
  String version, [
  void Function(Map<String, Object?>)? edit,
]) {
  final package = basicPackage();
  (package['case']! as Map<String, Object?>)['version'] = version;
  edit?.call(package);
  return scenarioFromMap(package);
}

void main() {
  final engine = engineFor(basicPackage());
  final scenario = engine.scenario;
  late final playthrough = played(engine, const [
    ...toHub,
    ChooseOption('opt_code'),
    RequestHint(),
    SubmitCode('42'),
    ChooseOption('opt_order'),
  ]);
  late final state = playthrough.state;
  late final bytes = codec.encode(playthrough);

  test('CRC32 check value', () {
    expect(crc32(utf8.encode('123456789')), 0xcbf43926);
  });

  test('round trip', () {
    final result = codec.restore(bytes, scenario) as Restored;
    expect(result.state, state);
    expect(historyOf(result.playthrough), historyOf(playthrough));
    expect(codec.encode(result.playthrough), bytes);
  });

  // When the format changes, keep this file and add its successor.
  test('the version 1 save fixture still loads', () {
    final fixture = File(fixturePath).readAsBytesSync();
    expect(restored(codec.restore(fixture, scenario)), state);
    expect(codec.saveVersion, 1);
    expect(fixture, bytes);
  });

  group('damaged', () {
    test('empty', () {
      expectRefused(codec.restore([], scenario), SaveProblem.corrupt);
    });

    test('cut at every length', () {
      for (var i = 0; i < bytes.length; i++) {
        expectRefused(
          codec.restore(bytes.sublist(0, i), scenario),
          SaveProblem.corrupt,
          'length $i',
        );
      }
    });

    test('every single bit flipped', () {
      for (var i = 0; i < bytes.length; i++) {
        for (var bit = 0; bit < 8; bit++) {
          final damaged = bytes.toList()..[i] ^= 1 << bit;
          expectRefused(
            codec.restore(damaged, scenario),
            SaveProblem.corrupt,
            'byte $i bit $bit',
          );
        }
      }
    });

    test('other content', () {
      for (final text in [
        'null',
        '[]',
        '{}',
        '1e999',
        '{"a":1e999}',
        '{"a":${'[' * 100000}${']' * 100000}}',
        ' ${utf8.decode(bytes)}',
      ]) {
        expectRefused(
          codec.restore(utf8.encode(text), scenario),
          SaveProblem.corrupt,
        );
      }
    });

    test('signed but with a wrong envelope', () {
      for (final change in <void Function(Map<String, Object?>)>[
        (b) => b.remove('save_version'),
        (b) => b['save_version'] = 0,
        (b) => b['extra'] = 1,
        (b) => b.remove('engine_version'),
        (b) => b['case_id'] = 'fx_elsewhere',
        (b) => b['state'] = 3,
      ]) {
        final body = bodyOf(bytes);
        change(body);
        expectRefused(
          codec.restore(sign(body), scenario),
          SaveProblem.corrupt,
          '$body',
        );
      }
    });
  });

  test('a newer save format', () {
    final body = bodyOf(bytes)
      ..['save_version'] = 2
      ..['something_new'] = true;
    expectRefused(
      codec.restore(sign(body), scenario),
      SaveProblem.newerSaveFormat,
    );
  });

  test('another case', () {
    expectRefused(
      codec.restore(
        edited(playthrough, (s) => s['case_id'] = 'fx_two'),
        scenario,
      ),
      SaveProblem.otherCase,
    );
  });

  group('hand edited', () {
    List<Object?> list(Map<String, Object?> s, String key) =>
        (s[key]! as List<Object?>).toList();
    void add(Map<String, Object?> s, String key, Object item) =>
        s[key] = list(s, key)..add(item);
    Map<String, Object?> map(Map<String, Object?> s, String key) => {
      ...s[key]! as Map<String, Object?>,
    };

    final unknown = <String, void Function(Map<String, Object?>)>{
      'node': (s) => s['node'] = 'n_none',
      'chapter': (s) => s['chapter'] = 'ch_none',
      'evidence': (s) => add(s, 'evidence', 'ev_none'),
      'timeline': (s) => add(s, 'timeline', 'tl_none'),
      'thread': (s) => add(s, 'threads', 'th_none'),
      'visited': (s) => add(s, 'visited', 'n_none'),
      'option': (s) => add(s, 'used_options', 'n_hub/opt_none'),
      'option node': (s) => add(s, 'used_options', 'n_intro/opt_code'),
      'option form': (s) => add(s, 'used_options', 'opt_code'),
      'puzzle': (s) => add(s, 'solved_puzzles', 'pz_none'),
      'hint puzzle': (s) => s['hints'] = map(s, 'hints')..['pz_none'] = 1,
      'flag': (s) => s['flags'] = map(s, 'flags')..['fx_none'] = 1,
    };
    final invalid = <String, void Function(Map<String, Object?>)>{
      'flag type': (s) => s['flags'] = map(s, 'flags')..['fx_on'] = 1,
      'flag missing': (s) => s['flags'] = map(s, 'flags')..remove('fx_on'),
      'thread missing': (s) => s['threads'] = ['th_locked'],
      'current thread locked': (s) {
        s['node'] = 'n_hub';
        s['threads'] = ['th_open'];
      },
      for (final key in [
        'evidence',
        'timeline',
        'threads',
        'visited',
        'used_options',
        'solved_puzzles',
      ])
        'repeated $key': (s) => add(s, key, list(s, key).first!),
      'on a branch': (s) {
        s['node'] = 'n_branch';
        add(s, 'visited', 'n_branch');
      },
      'on a solved puzzle': (s) => s['node'] = 'n_code',
      'on an unvisited node': (s) => s['node'] = 'n_end_good',
      'option not once': (s) => add(s, 'used_options', 'n_hub/opt_image'),
      'solved but never opened': (s) => add(s, 'solved_puzzles', 'pz_image'),
      'hint but never opened': (s) =>
          s['hints'] = map(s, 'hints')..['pz_image'] = 1,
      'too many hints': (s) => s['hints'] = map(s, 'hints')..['pz_code'] = 4,
      'zero hints': (s) => s['hints'] = map(s, 'hints')..['pz_code'] = 0,
      'negative actions': (s) => s['actions'] = -1,
      'fractional actions': (s) => s['actions'] = 1.5,
      'extra field': (s) => s['money'] = 1,
      'missing field': (s) => s.remove('visited'),
      'wrong type': (s) => s['evidence'] = 'ev_one',
    };
    for (final (problem, cases) in [
      (SaveProblem.unknownId, unknown),
      (SaveProblem.invalidState, invalid),
    ]) {
      cases.forEach((name, change) {
        test(name, () {
          expectRefused(
            codec.restore(edited(playthrough, change), scenario),
            problem,
          );
        });
      });
    }
  });

  group('package versions', () {
    test('a newer patch or minor loads and takes the package version', () {
      for (final version in ['1.0.1', '1.1.0', '1.10.0']) {
        final loaded = restored(codec.restore(bytes, versioned(version)));
        expect(loaded.toJson(), {...state.toJson(), 'case_version': version});
      }
    });

    test('new flags and open threads get their initial values', () {
      final newer = versioned('1.1.0', (p) {
        (p['flags']! as List<Object?>).add({'id': 'fx_new', 'initial': 7});
        (p['threads']! as List<Object?>).add({
          'id': 'th_new',
          'title_key': 't.th',
          'characters': ['fx_other'],
          'initially_unlocked': true,
        });
      });
      final loaded = restored(codec.restore(bytes, newer));
      expect(loaded.flags['fx_new'], 7);
      expect(loaded.flags['fx_count'], state.flags['fx_count']);
      expect(loaded.unlockedThreads.last, 'th_new');
      expect(Engine(newer).availableOptions(loaded), isEmpty);
      expect(
        Engine(newer).reduce(loaded, const RequestHint()).rejection,
        isNull,
      );
    });

    test('removed content is refused', () {
      final newer = versioned('1.1.0', (p) {
        (p['flags']! as List<Object?>).add({'id': 'fx_new', 'initial': 0});
      });
      final with_ = (codec.restore(bytes, newer) as Restored).playthrough;
      expectRefused(
        codec.restore(codec.encode(with_), versioned('1.2.0')),
        SaveProblem.unknownId,
      );
    });

    test('an older package is refused', () {
      final save = codec.encode(
        (codec.restore(bytes, versioned('1.2.3')) as Restored).playthrough,
      );
      for (final version in ['1.2.2', '1.1.9', '1.0.0']) {
        expectRefused(
          codec.restore(save, versioned(version)),
          SaveProblem.packageOlderThanSave,
        );
      }
    });

    test('another major is refused', () {
      for (final version in ['2.0.0', '0.9.0']) {
        expectRefused(
          codec.restore(bytes, versioned(version)),
          SaveProblem.differentMajorVersion,
        );
      }
    });

    CaseMigration step(int from, String to, [String? flag]) => CaseMigration(
      caseId: 'fx_case',
      fromMajor: from,
      toVersion: to,
      migrate: (s) => {
        ...s,
        if (flag != null)
          'flags': {...s['flags']! as Map<String, Object?>, flag: true},
      },
    );

    test('registered migrations chain across majors', () {
      final newer = versioned('3.1.0', (p) {
        (p['flags']! as List<Object?>).add({'id': 'fx_new', 'initial': false});
      });
      final migrating = SaveCodec(
        caseMigrations: [step(1, '2.0.0', 'fx_new'), step(2, '3.0.0')],
      );
      final loaded = restored(migrating.restore(bytes, newer));
      expect(loaded.caseVersion, '3.1.0');
      expect(loaded.flags['fx_new'], isTrue);
    });

    test('a registered migration can cover an older package', () {
      final save = codec.encode(
        (codec.restore(bytes, versioned('1.2.0')) as Restored).playthrough,
      );
      final migrating = SaveCodec(caseMigrations: [step(1, '1.0.0')]);
      expect(restored(migrating.restore(save, scenario)), state);
    });

    test('migrations that do not get there are refused, not looped', () {
      expectRefused(
        SaveCodec(caseMigrations: [step(1, '1.9.0')])
            .restore(bytes, versioned('2.0.0')),
        SaveProblem.differentMajorVersion,
      );
    });

    test('a throwing or wrong migration is refused', () {
      final throwing = SaveCodec(
        caseMigrations: [
          CaseMigration(
            caseId: 'fx_case',
            fromMajor: 1,
            toVersion: '2.0.0',
            migrate: (s) => throw StateError('no'),
          ),
        ],
      );
      expectRefused(
        throwing.restore(bytes, versioned('2.0.0')),
        SaveProblem.caseMigrationFailed,
      );
      expectRefused(
        SaveCodec(caseMigrations: [step(1, '2.0.0', 'fx_none')])
            .restore(bytes, versioned('2.0.0')),
        SaveProblem.unknownId,
      );
    });
  });

  group('save format migration', () {
    // A test-only version 2 that records nothing new.
    Map<String, Object?> toTwo(Map<String, Object?> envelope) => {...envelope};
    final two = SaveCodec(formatMigrations: [toTwo]);
    final fixture = File(fixturePath).readAsBytesSync();

    test('a version 1 save loads and is written as version 2', () {
      expect(two.saveVersion, 2);
      final loaded = two.restore(fixture, scenario) as Restored;
      expect(loaded.state, state);
      expect(bodyOf(two.encode(loaded.playthrough))['save_version'], 2);
    });

    test('steps run in order, each on the result of the one before', () {
      final seen = <Object?>[];
      Map<String, Object?> record(Map<String, Object?> envelope) {
        seen.add(envelope['save_version']);
        return envelope;
      }

      final three = SaveCodec(formatMigrations: [record, record]);
      restored(three.restore(fixture, scenario));
      expect(seen, [1, 2]);
      seen.clear();
      restored(
        three.restore(sign(bodyOf(fixture)..['save_version'] = 2), scenario),
      );
      expect(seen, [2]);
    });

    test('a throwing step is refused', () {
      final broken = SaveCodec(
        formatMigrations: [(envelope) => throw StateError('no')],
      );
      expectRefused(
        broken.restore(fixture, scenario),
        SaveProblem.formatMigrationFailed,
      );
    });
  });

  group('history', () {
    final interleaved = engineFor(interleavedPackage());
    late final long = played(interleaved, interleavedRoute);
    Restored again(Playthrough p, [Scenario? s]) {
      final result = codec.restore(codec.encode(p), s ?? interleaved.scenario);
      expect(result, isA<Restored>(), reason: '$result');
      return result as Restored;
    }

    test('starts with the opening and keeps every action in order', () {
      final history = again(long).playthrough.history;
      expect(history.first.action, isNull);
      expect('${history.first.events}', '${interleaved.start().events}');
      expect(
        [for (final step in history.skip(1)) step.action!.toJson()],
        [for (final action in interleavedRoute) action.toJson()],
      );
      expect(long.state.visited.where((id) => id == 'n_aside'), hasLength(1));
      final threads = [
        for (final event in history.expand((step) => step.events))
          ?switch (event) {
            MessageShown(:final threadId) => threadId,
            ChoiceOffered(:final threadId) => threadId,
            _ => null,
          },
      ];
      expect(threads.join(' '), contains('th_open th_locked th_open'));
      expect(
        history
            .expand((step) => step.events)
            .whereType<MessageShown>()
            .where((m) => m.nodeId == 'n_aside'),
        hasLength(3),
      );
      final kinds = [
        for (final step in history.skip(6).take(3))
          step.events.first.runtimeType,
      ];
      expect(kinds, [HintRevealed, AnswerIncorrect, PuzzleSolved]);
    });

    test('gives the chosen option and its text key', () {
      final chosen = [
        for (final step in again(long).playthrough.history)
          if (step.action case ChooseOption(:final optionId))
            (step.nodeId, optionId, step.choiceTextKey),
      ];
      expect(chosen.first, ('n_hub', 'opt_aside', 't.aside'));
      expect(chosen[1], ('n_hub', 'opt_code', 't.opt'));
    });

    test('a refused action is not recorded', () {
      final turn = long.apply(const SubmitCode('42'));
      expect(turn.result.rejection, Rejection.wrongAction);
      expect(turn.playthrough, same(long));
    });

    test('cannot be changed from outside', () {
      final items = ['it_b', 'it_c', 'it_a'];
      final p = played(engine, [
        ...toHub,
        const ChooseOption('opt_order'),
        SubmitOrder(items),
      ]);
      final before = historyOf(p);
      items.clear();
      expect(historyOf(p), before);
      expect(() => p.history.clear(), throwsUnsupportedError);
      expect(() => p.history.last.events.clear(), throwsUnsupportedError);
      expect(
        () => (p.history.last.action! as SubmitOrder).itemIds.clear(),
        throwsUnsupportedError,
      );
    });

    test('keeps any accepted text, also a lone surrogate', () {
      final p = played(engine, const [
        ...toHub,
        ChooseOption('opt_code'),
        SubmitCode('\ud800'),
      ]);
      expect(historyOf(again(p, scenario).playthrough), historyOf(p));
    });

    List<int> tampered(
      void Function(Map<String, Object?> journal, List<Object?> steps) change,
    ) {
      final body = bodyOf(codec.encode(long));
      final journal = body['journal']! as Map<String, Object?>;
      change(journal, journal['steps']! as List<Object?>);
      return sign(body);
    }

    Map<String, Object?> at(List<Object?> steps, int i) =>
        steps[i]! as Map<String, Object?>;

    final changes =
        <String, void Function(Map<String, Object?>, List<Object?>)>{
          'no steps': (j, s) => s.clear(),
          'a step missing': (j, s) => s.removeLast(),
          'a step repeated': (j, s) => s.add(s.last),
          'no opening': (j, s) => s[0] = s[1],
          'another opening': (j, s) => at(s, 0)['events'] = <Object?>[],
          'another action': (j, s) =>
              at(s, 7)['action'] = const SubmitCode('40').toJson()..['x'] = 1,
          'a refused action': (j, s) =>
              at(s, 1)['action'] = const RequestHint().toJson(),
          'a right answer made wrong': (j, s) =>
              at(s, 8)['action'] = const SubmitCode('41').toJson(),
          'steps swapped': (j, s) {
            final step = s[5];
            s[5] = s[6];
            s[6] = step;
          },
          'events removed': (j, s) => at(s, 3)['events'] = <Object?>[],
          'another text key': (j, s) => at(s, 3)['text_key'] = 't.other',
          'another node': (j, s) => at(s, 3)['node'] = 'n_intro',
          'unknown event': (j, s) => at(s, 0)['events'] = [
            {'type': 'money'},
          ],
          'unknown step field': (j, s) => at(s, 1)['x'] = 1,
          'unknown journal field': (j, s) => j['x'] = 1,
          'a base that does not fit': (j, s) => j['base'] = {'steps': 2},
          'steps of the wrong type': (j, s) => j['steps'] = 3,
        };
    changes.forEach((name, change) {
      test('tampered: $name', () {
        expectRefused(
          codec.restore(tampered(change), interleaved.scenario),
          SaveProblem.invalidHistory,
        );
      });
    });

    test('a state the journal does not lead to is refused', () {
      // Each still fits the package on its own.
      for (final change in <void Function(Map<String, Object?>)>[
        (s) => s['flags'] = {
          ...s['flags']! as Map<String, Object?>,
          'fx_count': 40,
        },
        (s) => s['evidence'] = ['ev_one'],
        (s) => s['hints'] = <String, Object?>{},
      ]) {
        expectRefused(
          codec.restore(edited(long, change), interleaved.scenario),
          SaveProblem.invalidHistory,
        );
      }
    });

    /// A newer minor in which the aside now collects evidence and leads to
    /// another node, so the old actions no longer replay the same.
    Scenario changed() {
      final package = interleavedPackage();
      (package['case']! as Map<String, Object?>)['version'] = '1.1.0';
      entry(package, 'nodes', 'n_aside')
        ..['effects'] = [
          {'add_to_flag': 'fx_count', 'by': 5},
        ]
        ..['text_key'] = 't.m3';
      return scenarioFromMap(package);
    }

    test('a newer minor with a replay difference keeps the history', () {
      final newer = changed();
      final first = again(long, newer).playthrough;
      expect(historyOf(first), historyOf(long));
      expect(first.state.flags, long.state.flags);

      // Play on, save, and load again under the new version.
      var on = first;
      for (final action in const [ChooseOption('opt_aside'), Continue()]) {
        on = advance(on, action);
      }
      final second = again(on, newer).playthrough;
      expect(second.state, on.state);
      expect(historyOf(second), historyOf(on));
      expect(
        second.state.flags['fx_count'],
        (long.state.flags['fx_count']! as int) + 5,
      );
      expect(second.journalJson()['base'], {
        'steps': long.history.length,
        'state': first.state.toJson(),
      });

      // What was played since the update is still verified.
      final body = bodyOf(codec.encode(on));
      final steps =
          (body['journal']! as Map<String, Object?>)['steps']! as List<Object?>;
      at(steps, steps.length - 1)['events'] = <Object?>[];
      expectRefused(
        codec.restore(sign(body), newer),
        SaveProblem.invalidHistory,
      );
    });

    test('a save of another engine version is not replayed', () {
      final body = bodyOf(codec.encode(long))..['engine_version'] = '0.0.9';
      final journal = body['journal']! as Map<String, Object?>;
      final steps = journal['steps']! as List<Object?>;
      at(steps, 0)['events'] = <Object?>[];
      final result = codec.restore(sign(body), interleaved.scenario);
      expect((result as Restored).state, long.state);
    });

    test('is bounded', () {
      var p = played(engine, const [...toHub, ChooseOption('opt_code')]);
      while (p.history.length <= maxHistorySteps) {
        p = advance(p, const SubmitCode('41'));
      }
      final turn = p.apply(const SubmitCode('42'));
      expect(turn.result.rejection, Rejection.historyFull);
      expect(turn.playthrough, same(p));

      final watch = Stopwatch()..start();
      final bytes = codec.encode(p);
      final encode = watch.elapsedMilliseconds;
      watch.reset();
      expect(codec.restore(bytes, scenario), isA<Restored>());
      // ignore: avoid_print
      print(
        'full history: ${bytes.length} bytes, '
        'encode $encode ms, restore ${watch.elapsedMilliseconds} ms',
      );
      expect(bytes.length, lessThan(maxSaveBytes));

      final body = bodyOf(bytes);
      final steps =
          (body['journal']! as Map<String, Object?>)['steps']! as List<Object?>;
      steps.add(steps.last);
      (body['state']! as Map<String, Object?>)['actions'] = steps.length - 1;
      expectRefused(
        codec.restore(sign(body), scenario),
        SaveProblem.invalidHistory,
      );
    });

    test('a huge file is refused unread', () {
      expectRefused(
        codec.restore(List.filled(maxSaveBytes + 1, 0x5b), scenario),
        SaveProblem.corrupt,
      );
    });
  });
}
