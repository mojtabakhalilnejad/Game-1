/// The save set of the upgrade check, on made-up cases, and the kept sets of
/// the current case versions.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/src/save_set.dart';
import 'package:test/test.dart';

import '../bin/save_set.dart' as command;
import 'save_support.dart';
import 'support.dart';

typedef Package = Map<String, Object?>;

List<Object?> options(Package p) =>
    entry(p, 'nodes', 'n_hub')['options']! as List<Object?>;

SaveSet setOf([void Function(Package)? edit]) {
  final package = basicPackage();
  edit?.call(package);
  return buildSaveSet(scenarioFromMap(package));
}

void main() {
  final engine = engineFor(basicPackage());
  final set = buildSaveSet(engine.scenario);
  final games = {
    for (final MapEntry(key: name, value: bytes) in set.saves.entries)
      name: (codec.restore(bytes, engine.scenario) as Restored).playthrough,
  };
  Iterable<GameEvent> eventsOf(Playthrough game) => [
    for (final step in game.history) ...step.events,
  ];

  group('the set of a made-up case', () {
    test('restores whole', () {
      expect(set.missing, isEmpty);
      expect(set.impossible, ['puzzle pz_report: no wrong answer']);
      expect(games.length, set.saves.length);
      for (final MapEntry(key: name, value: game) in games.entries) {
        expect(codec.encode(game), set.saves[name], reason: name);
        expect(game.runId, saveSetRunId, reason: name);
      }
    });

    // Worked out from the saves, not from what the builder says it did.
    test(
      'rests on every node, takes every option and reaches every ending',
      () {
        final rested = {for (final game in games.values) game.state.nodeId};
        final visited = {
          for (final game in games.values) ...game.state.visited,
        };
        final taken = {
          for (final game in games.values)
            for (final step in game.history)
              if (step.action case ChooseOption(:final optionId))
                '${step.nodeId}/$optionId',
        };
        final scenario = engine.scenario;
        expect(visited, scenario.nodes.keys.toSet());
        expect(rested, {
          for (final node in scenario.nodes.values)
            if (node is! BranchNode) node.id,
        });
        expect(taken, {
          for (final node in scenario.nodes.values)
            if (node is ChoiceNode)
              for (final option in node.options) '${node.id}/${option.id}',
        });
        expect({
          for (final game in games.values)
            for (final event in eventsOf(game).whereType<EndingReached>())
              event.endingId,
        }, scenario.endings.keys.toSet());
      },
    );

    test('holds each puzzle after a wrong answer, with hints and solved', () {
      for (final puzzle in engine.scenario.puzzles.values) {
        final id = puzzle.id;
        final hints = games['puzzle:$id:hints']!;
        expect(hints.state.hintsUsed[id], puzzle.hints.length, reason: id);
        expect(hints.state.solvedPuzzles, isNot(contains(id)));
        expect(games['puzzle:$id:solved']!.state.solvedPuzzles, contains(id));
        if (puzzle is AccusationPuzzle) continue;
        final wrong = games['puzzle:$id:wrong']!;
        expect(eventsOf(wrong).last, isA<AnswerIncorrect>(), reason: id);
        expect(wrong.state.hintsUsed[id], isNull, reason: id);
      }
    });

    test('is the same bytes each time, one sorted line for each save', () {
      final lines = set.toLines();
      expect(setOf().toLines(), lines);
      final names = set.saves.keys.toList();
      expect(names, [...names]..sort());
      expect(readSaveLines(lines), set.saves);
      for (final junk in ['', 'a\t{}', 'a\t{}\na\t{}\n', 'a\n', '\t{}\n']) {
        expect(
          () => readSaveLines(utf8.encode(junk)),
          throwsFormatException,
          reason: junk,
        );
      }
    });
  });

  group('a set that would not cover the case says so:', () {
    test('an option that is never offered', () {
      final missing = setOf((p) {
        options(p).add({
          'id': 'opt_never',
          'text_key': 't.opt',
          'next': 'n_hub',
          'when': {'has_evidence': 'ev_three'},
        });
      }).missing;
      expect(missing, ['no save takes option n_hub/opt_never']);
    });

    test('a node and an ending that play never comes to', () {
      final missing = setOf((p) {
        // The first outcome now always matches, so the second never does.
        final report = entry(p, 'puzzles', 'pz_report');
        ((report['outcomes']! as List<Object?>).first!
                as Package)['requires_correct'] =
            <Object?>[];
      }).missing;
      expect(missing, [
        'no save rests on node n_end_bad',
        'no save passes node n_end_bad',
        'no save at ending end_bad',
      ]);
    });

    test('a puzzle that play never comes to', () {
      final missing = setOf((p) {
        options(p).removeWhere((o) => (o! as Package)['id'] == 'opt_order');
        final done = options(p).last! as Package;
        done['when'] = {'puzzle_solved': 'pz_code'};
      }).missing;
      expect(
        missing,
        containsAll([
          'no save passes node n_order',
          'no save with the hints of puzzle pz_order',
          'no save that solved puzzle pz_order',
        ]),
      );
    });

    test('a search cut short', () {
      final cut = buildSaveSet(engine.scenario, maxStates: 3);
      expect(cut.missing.first, 'the search stopped at 3 states');
      expect(cut.states, 4);
    });
  });

  test('a contradiction with one collected candidate has no wrong answer', () {
    final found = setOf((p) {
      entry(p, 'puzzles', 'pz_contra')['candidates'] = [
        'ev_two',
        'ev_three',
        'ev_four',
      ];
      (p['evidence']! as List<Object?>).add({
        'id': 'ev_four',
        'kind': 'log',
        'title_key': 't.e',
        'body_key': 't.e',
      });
    });
    expect(found.impossible, contains('puzzle pz_contra: no wrong answer'));
    expect(found.saves, contains('puzzle:pz_contra:solved'));
    expect(found.saves, isNot(contains('puzzle:pz_contra:wrong')));
  });

  test(
    'a wrong answer is found after a detour that no condition asks about',
    () {
      final found = setOf((p) {
        entry(p, 'puzzles', 'pz_contra')['candidates'] = [
          'ev_two',
          'ev_four',
          'ev_five',
        ];
        for (final id in ['ev_four', 'ev_five']) {
          (p['evidence']! as List<Object?>).add({
            'id': id,
            'kind': 'log',
            'title_key': 't.e',
            'body_key': 't.e',
          });
        }
        // Back where it started, with one more candidate collected.
        options(p).add({
          'id': 'opt_look',
          'text_key': 't.opt',
          'next': 'n_hub',
          'effects': [
            {'add_evidence': 'ev_four'},
          ],
        });
      });
      expect(found.impossible, ['puzzle pz_report: no wrong answer']);
      expect(found.saves, contains('puzzle:pz_contra:wrong'));
    },
  );

  group('the command', () {
    late Directory temp;
    late String caseFolder;
    late File file;

    setUp(() {
      temp = Directory.systemTemp.createTempSync('save_set');
      addTearDown(() => temp.deleteSync(recursive: true));
      caseFolder = '${temp.path}/fx';
      Directory(caseFolder).createSync();
      File('$caseFolder/case.json')
          .writeAsStringSync(jsonEncode(basicPackage()));
      file = File('${temp.path}/saves/fx/1.0.0.saves.gz');
    });

    int run() => command.run([caseFolder, '${temp.path}/saves']);
    void register(List<String> versions) => File('$caseFolder/published.json')
        .writeAsStringSync(
          jsonEncode({
            'format': 1,
            'versions': [
              for (final version in versions) {'version': version},
            ],
          }),
        );

    test('writes the set by the folder name and version', () {
      register([]);
      expect(run(), 0);
      final bytes = file.readAsBytesSync();
      // No time, and no operating system, in the gzip header.
      expect(bytes.sublist(4, 8), [0, 0, 0, 0]);
      expect(bytes[9], 255);
      expect(gzip.decode(bytes), set.toLines());
      // Unpublished: written again, to the same bytes.
      expect(run(), 0);
      expect(file.readAsBytesSync(), bytes);
    });

    test('never writes the set of a published version', () {
      register(['1.0.0']);
      expect(run(), 1);
      expect(file.existsSync(), isFalse);
      register(['0.9.0']);
      file
        ..createSync(recursive: true)
        ..writeAsStringSync('kept');
      register(['0.9.0', '1.0.0']);
      expect(run(), 1);
      expect(file.readAsStringSync(), 'kept');
    });

    test('writes nothing if the case is not covered', () {
      final package = basicPackage();
      options(package).add({
        'id': 'opt_never',
        'text_key': 't.opt',
        'next': 'n_hub',
        'when': {'has_evidence': 'ev_three'},
      });
      File('$caseFolder/case.json').writeAsStringSync(jsonEncode(package));
      expect(run(), 1);
      expect(file.existsSync(), isFalse);
    });

    test('tells a usage or reading problem apart', () {
      expect(command.run([caseFolder]), 2);
      File('$caseFolder/published.json').writeAsStringSync('[]');
      expect(run(), 2);
      File('$caseFolder/case.json').deleteSync();
      expect(run(), 2);
      expect(file.existsSync(), isFalse);
    });
  });

  // A published set is never written again, so only an unpublished one is
  // compared: an engine or format version alone changes its bytes.
  group('the kept set of the current version', () {
    for (final folder in Directory(
      '$repositoryRoot/scenarios',
    ).listSync().whereType<Directory>()) {
      final name = folder.uri.pathSegments.lastWhere((s) => s.isNotEmpty);
      test(name, () {
        final scenario = parseScenario(
          File('${folder.path}/case.json').readAsStringSync(),
        );
        final version = scenario.info.version;
        final file = File('$repositoryRoot/saves/$name/$version.saves.gz');
        expect(
          file.existsSync(),
          isTrue,
          reason: 'write it: dart run bin/save_set.dart',
        );
        final register = File('${folder.path}/published.json');
        final published =
            register.existsSync() &&
            (readJson(register.path)['versions']! as List<Object?>).any(
              (record) => (record! as Package)['version'] == version,
            );
        if (published) return;
        expect(
          gzip.decode(file.readAsBytesSync()),
          buildSaveSet(scenario).toLines(),
          reason:
              'not what this engine writes for $name $version: write it again '
              'with dart run bin/save_set.dart',
        );
      });
    }
  });
}
