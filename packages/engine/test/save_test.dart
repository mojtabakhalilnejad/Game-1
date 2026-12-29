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

/// A save of [state] after [change], signed again like a careful hand edit.
List<int> edited(
  GameState state,
  void Function(Map<String, Object?> state) change,
) {
  final body = bodyOf(codec.encode(state));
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
  late final state = play(engine, const [
    ...toHub,
    ChooseOption('opt_code'),
    RequestHint(),
    SubmitCode('42'),
    ChooseOption('opt_order'),
  ]).state;
  late final bytes = codec.encode(state);

  test('CRC32 check value', () {
    expect(crc32(utf8.encode('123456789')), 0xcbf43926);
  });

  test('round trip', () {
    expect(restored(codec.restore(bytes, scenario)), state);
    expect(codec.encode(state), bytes);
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
      codec.restore(edited(state, (s) => s['case_id'] = 'fx_two'), scenario),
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
            codec.restore(edited(state, change), scenario),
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
      final with_ = restored(codec.restore(bytes, newer));
      expectRefused(
        codec.restore(codec.encode(with_), versioned('1.2.0')),
        SaveProblem.unknownId,
      );
    });

    test('an older package is refused', () {
      final save = codec.encode(
        restored(codec.restore(bytes, versioned('1.2.3'))),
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
        restored(codec.restore(bytes, versioned('1.2.0'))),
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
      final loaded = restored(two.restore(fixture, scenario));
      expect(loaded, state);
      expect(bodyOf(two.encode(loaded))['save_version'], 2);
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
}
