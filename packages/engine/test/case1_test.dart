/// Plays case 1 from disk. Nothing about the story is written here: actions,
/// answers and endings all come from the package.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/src/reachability.dart';
import 'package:test/test.dart';

import 'case1_support.dart';
import 'support.dart';

void main() {
  final json = File('$repositoryRoot/$caseDirectory/case.json')
      .readAsStringSync();
  final engine = Engine(parseScenario(json));
  late final Map<String, List<GameAction>> routes;
  setUpAll(() => routes = routesToEndings(engine));

  test('every ending in the package can be reached', () {
    expect(engine.scenario.endings, hasLength(3));
    expect(routes.keys.toSet(), engine.scenario.endings.keys.toSet());
  });

  // What restoring after an update asks; a no here would refuse a good save.
  test('an ending is found from every step of the longest route', () {
    for (final step in case1Steps(engine)) {
      expect(
        searchEnding(engine, step.state),
        EndingSearch.reachable,
        reason: step.state.nodeId,
      );
    }
  });

  test('the validator reaches the same endings', () {
    final run = Process.runSync('python3', [
      'tools/validator/validate.py',
      caseDirectory,
      '--json',
    ], workingDirectory: repositoryRoot);
    expect(run.exitCode, 0, reason: '${run.stdout}${run.stderr}');
    final report = jsonDecode(run.stdout as String) as Map<String, Object?>;
    final summary = report['summary']! as Map<String, Object?>;
    expect(
      (summary['endings_reached']! as List<Object?>).toSet(),
      routes.keys.toSet(),
    );
  });

  test('each ending replays from JSON to identical states and events', () {
    for (final MapEntry(key: ending, value: route) in routes.entries) {
      final recorded = jsonEncode([for (final a in route) a.toJson()]);
      var first = engine.start();
      var second = Engine(parseScenario(json)).start();
      for (final item in jsonDecode(recorded) as List<Object?>) {
        final action = GameAction.fromJson(item);
        final restored = GameState.fromJson(
          jsonDecode(jsonEncode(second.state.toJson())),
        );
        first = accept(engine, first.state, action);
        second = accept(engine, restored, action);
        expect(second.state, first.state);
        expect('${second.events}', '${first.events}');
      }
      expect(first.events.whereType<EndingReached>().single.endingId, ending);
      expect(first.state.actionCount, route.length);
    }
  });

  test('asking for every hint does not change the endings', () {
    for (final MapEntry(key: ending, value: route) in routes.entries) {
      var plain = engine.start();
      var helped = engine.start();
      var asked = 0;
      for (final action in route) {
        final node = engine.scenario.nodes[helped.state.nodeId]!;
        if (node is PuzzleNode) {
          final hints = engine.scenario.puzzles[node.puzzle]!.hints;
          for (var i = 0; i < hints.length; i++) {
            helped = accept(engine, helped.state, const RequestHint());
            asked++;
          }
          expect(engine.revealedHints(helped.state, node.puzzle), hints);
          expect(
            engine.reduce(helped.state, const RequestHint()).rejection,
            Rejection.noMoreHints,
          );
        }
        plain = accept(engine, plain.state, action);
        helped = accept(engine, helped.state, action);
        expect('${helped.events}', '${plain.events}');
        expect(helped.state.toJson(), {
          ...plain.state.toJson(),
          'hints': helped.state.hintsUsed,
          'actions': plain.state.actionCount + asked,
        });
      }
      expect(asked, greaterThan(0));
      expect(helped.events.whereType<EndingReached>().single.endingId, ending);
    }
  });
}
