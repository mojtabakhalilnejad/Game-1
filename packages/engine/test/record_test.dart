/// The pure half of the profile: hash, figures and nicknames.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/src/sha256.dart';
import 'package:test/test.dart';

import 'case1_support.dart';
import 'support.dart';

final r0 = sha256Hex([0]);
const r1 = '1111111111111111111111111111111111111111111111111111111111111111';

RunResult result(
  String runId,
  String caseId,
  int? total, {
  String rubric = r1,
  NotCounted? notCounted,
  String finishedAt = '2026-01-01T00:00:00Z',
}) => RunResult(
  runId: runId,
  playerId: 'p',
  caseId: caseId,
  caseVersion: '1.0.0',
  rubricVersion: notCounted == NotCounted.noRubric ? null : 1,
  rubricSha256: notCounted == NotCounted.noRubric ? null : rubric,
  engineVersion: engineVersion,
  endingId: 'end',
  sections: [if (total != null) SectionResult('s', total, scoreTotal)],
  total: total,
  notCounted: notCounted,
  finishedAt: finishedAt,
);

void main() {
  test('SHA-256 known values, over every padding length', () {
    expect(
      sha256Hex([]),
      'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    );
    expect(
      sha256Hex(utf8.encode('abc')),
      'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad',
    );
    expect(
      sha256Hex(
        utf8.encode('abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq'),
      ),
      '248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1',
    );
    expect(
      sha256Hex(List.filled(1000000, 0x61)),
      'cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0',
    );
  });

  group('the rubric hash', () {
    final source = File('$repositoryRoot/$caseDirectory/case.json')
        .readAsStringSync();
    String hash(Map<String, Object?> package) =>
        scenarioFromMap(package).scoring!.sha256;
    Map<String, Object?> package() =>
        jsonDecode(source) as Map<String, Object?>;

    test('covers the canonical scoring block', () {
      final scoring = package()['scoring']! as Map<String, Object?>;
      expect(hash(package()), sha256Hex(utf8.encode(canonicalJson(scoring))));
      // Key order and layout are not part of it.
      final reordered = package()
        ..['scoring'] = {
          for (final key in scoring.keys.toList().reversed) key: scoring[key],
        };
      expect(hash(reordered), hash(package()));
    });

    test('is 64 lowercase hex digits', () {
      expect(hash(package()), matches(RegExp(r'^[0-9a-f]{64}$')));
    });

    test('changes with any change to the block', () {
      final changed = package();
      (changed['scoring']! as Map<String, Object?>)['version'] = 99;
      expect(hash(changed), isNot(hash(package())));
    });
  });

  group('the personal record', () {
    const rubrics = {'a': r1, 'b': r1, 'c': r1};

    test('best per case, total, and no replay added up', () {
      final record = PersonalRecord([
        result('1', 'a', 40),
        result('2', 'a', 90),
        result('3', 'a', 60),
        result('4', 'b', 70),
      ], rubrics);
      expect(record.best['a']!.runId, '2');
      expect(record.total, 160);
      expect(record.average, isNull);
      expect(record.history, hasLength(4));
    });

    test('average from three cases on', () {
      final record = PersonalRecord([
        result('1', 'a', 100),
        result('2', 'b', 50),
        result('3', 'c', 0),
      ], rubrics);
      expect(record.average, 50);
    });

    test('the earlier result wins a tie, whatever the clock said', () {
      final record = PersonalRecord([
        result('first', 'a', 80, finishedAt: '2026-05-01T00:00:00Z'),
        // The phone's clock went back.
        result('second', 'a', 80, finishedAt: '2020-01-01T00:00:00Z'),
      ], rubrics);
      expect(record.best['a']!.runId, 'first');
      expect(record.history.map((r) => r.runId), ['first', 'second']);
    });

    test('old rubrics and runs not counted stay in the history only', () {
      final record = PersonalRecord([
        result('old', 'a', 100, rubric: r0),
        result('crossed', 'a', null, notCounted: NotCounted.versionsChanged),
        result('now', 'a', 10),
        result('gone', 'z', 100),
      ], rubrics);
      expect(record.best.keys, ['a']);
      expect(record.total, 10);
      expect(record.history, hasLength(4));
      expect(record.isCurrent(record.history.first), isFalse);
      expect(record.history.first.rubricVersion, 1);
    });

    test('a contradictory result is refused', () {
      Map<String, Object?> section(String id, int points, int max) => {
        'id': id,
        'points': points,
        'max': max,
      };
      final good = {
        ...result('1', 'a', 40).toJson(),
        'sections': [section('s', 30, 60), section('t', 10, 40)],
      };
      final none = result(
        '2',
        'a',
        null,
        notCounted: NotCounted.versionsChanged,
      ).toJson();
      expect(RunResult.fromJson(good).toJson(), good);
      expect(RunResult.fromJson(none).toJson(), none);
      for (final bad in [
        for (final sections in [
          <Object>[],
          [section('s', 30, 60), section('s', 10, 40)],
          [section('s', 40, 60), section('t', 10, 40)],
          [section('s', 30, 50), section('t', 10, 40)],
          [section('s', 61, 60), section('t', -21, 40)],
          [section('s', 40, 100), section('t', 0, 0)],
          [
            {...section('s', 40, 100), 'extra': 1},
          ],
        ])
          {...good, 'sections': sections},
        {...good, 'rubric_sha256': null},
        {...good, 'rubric_sha256': ''},
        {...good, 'rubric_version': null},
        {...good}..remove('hint_points'),
        {...good, 'hint_points': -1},
        {...good, 'hint_points': 101},
        {...good, 'hint_points': 1},
        {...good, 'total': null},
        {...none, 'total': 0},
        {...none, 'sections': good['sections']},
        {...none, 'reason': 'noRubric'},
        {...none, 'reason': 'profileDeleted'},
        {...none, 'rubric_sha256': null, 'rubric_version': null},
      ]) {
        expect(
          () => RunResult.fromJson(bad),
          throwsFormatException,
          reason: '$bad',
        );
      }
    });

    test('a rubric is checked whether or not the run counts', () {
      for (final reason in [null, NotCounted.versionsChanged]) {
        final good = result(
          '1',
          'a',
          reason == null ? 40 : null,
          notCounted: reason,
        ).toJson();
        expect(RunResult.fromJson(good).toJson(), good);
        for (final bad in [
          {...good, 'rubric_version': 0},
          {...good, 'rubric_version': -1},
          {...good, 'rubric_sha256': ''},
          {...good, 'rubric_sha256': 'r1'},
          {...good, 'rubric_sha256': r1.substring(1)},
          {...good, 'rubric_sha256': '${r1}1'},
          {...good, 'rubric_sha256': '$r1\n'},
          {...good, 'rubric_sha256': 'A' * 64},
          {...good, 'rubric_sha256': 'g' * 64},
        ]) {
          expect(
            () => RunResult.fromJson(bad),
            throwsFormatException,
            reason: '$bad',
          );
        }
      }
    });

    test('a result survives its JSON form', () {
      for (final r in [
        result('1', 'a', 40),
        result('2', 'a', null, notCounted: NotCounted.noRubric),
      ]) {
        expect(RunResult.fromJson(r.toJson()).toJson(), r.toJson());
      }
      for (final bad in <Object?>[
        null,
        <String, Object?>{},
        result('1', 'a', 101).toJson(),
        {...result('1', 'a', 1).toJson(), 'status': 'not_counted'},
        {...result('1', 'a', 1).toJson(), 'extra': 1},
      ]) {
        expect(() => RunResult.fromJson(bad), throwsFormatException);
      }
    });
  });

  group('a nickname', () {
    int length(String s) => s.runes.length;

    test('is trimmed and at most 24 characters', () {
      expect(cleanNickname('  name  ', length), 'name');
      expect(cleanNickname('a' * 24, length), 'a' * 24);
      expect(cleanNickname('a' * 25, length), isNull);
      expect(cleanNickname('   ', length), '');
      expect(cleanNickname('\u200c\u200c', length), '');
      // The count is the caller's: what the player sees as one character.
      expect(cleanNickname('e\u0301' * 24, (s) => 24), 'e\u0301' * 24);
      expect(cleanNickname('a${'\u0301' * 500}', (s) => 1), isNull);
    });

    test('keeps the Persian half space', () {
      const name = '\u0645\u06cc\u200c\u0631\u0648';
      expect(cleanNickname(name, length), name);
    });

    test('has no control or direction character', () {
      for (final c in [
        0, 9, 10, 0x1f, 0x7f, 0x85, 0x061c, 0x200e, 0x200f, 0x2028, 0x202a, //
        0x202d, 0x202e, 0x2066, 0x2069, 0xd800,
      ]) {
        expect(
          cleanNickname('a${String.fromCharCode(c)}b', length),
          isNull,
          reason: c.toRadixString(16),
        );
      }
    });
  });
}
