/// Guards on the source in `lib/`: no story, and nothing impure.
library;

import 'dart:io';

import 'package:test/test.dart';

import 'support.dart';

void main() {
  final sources = {
    for (final file in Directory(
      'lib',
    ).listSync(recursive: true).whereType<File>())
      file.path: file.readAsStringSync(),
  };

  /// Every id declared anywhere in case 1, plus the case's own id.
  Set<String> storyIds() {
    final ids = <String>{};
    void walk(Object? value) {
      if (value is Map<String, Object?>) {
        if (value['id'] case final String id) ids.add(id);
        value.values.forEach(walk);
      } else if (value is List<Object?>) {
        value.forEach(walk);
      }
    }

    walk(readJson('$repositoryRoot/scenarios/nilan-folio/case.json'));
    return ids;
  }

  test('lib has no ids from case 1', () {
    final ids = storyIds();
    expect(ids.length, greaterThan(100));
    for (final id in ids) {
      // Compound ids are searched as words. Plain words such as a character
      // called "player" are only a problem as a string literal.
      final pattern = id.contains('_')
          ? RegExp('\\b$id\\b')
          : RegExp('[\'"]$id[\'"]');
      for (final MapEntry(key: path, value: source) in sources.entries) {
        expect(pattern.hasMatch(source), isFalse, reason: "'$id' in $path");
      }
    }
  });

  test('lib has no text in the script of the case', () {
    final arabicScript = RegExp('[\u0600-\u06FF]');
    for (final MapEntry(key: path, value: source) in sources.entries) {
      expect(arabicScript.hasMatch(source), isFalse, reason: path);
    }
  });

  test(
    'only save_files.dart does IO and isolates, and the core never imports it',
    () {
      for (final MapEntry(key: path, value: source) in sources.entries) {
        if (path.endsWith('save_files.dart') ||
            source.contains("part of '../save_files.dart';")) {
          continue;
        }
        expect(source, isNot(contains("save_files.dart';")), reason: path);
      }
      expect(
        sources.keys.where((p) => p.endsWith('save_files.dart')).length,
        1,
      );
    },
  );

  test('lib uses no Flutter, clock or randomness, and no other IO', () {
    final import = RegExp('^(?:import|export) [\'"]([^\'"]+)', multiLine: true);
    for (final MapEntry(key: path, value: source) in sources.entries) {
      for (final match in import.allMatches(source)) {
        final target = match[1]!;
        expect(
          target == 'dart:convert' ||
              !target.contains(':') ||
              (path == 'lib/save_files.dart' &&
                  const {
                    'dart:io',
                    'dart:isolate',
                    'dart:typed_data',
                  }.contains(target)),
          isTrue,
          reason: '$target in $path',
        );
      }
      expect(
        RegExp(r'\b(DateTime|Stopwatch|Timer|Random)\b').hasMatch(source),
        isFalse,
        reason: path,
      );
    }
  });
}
