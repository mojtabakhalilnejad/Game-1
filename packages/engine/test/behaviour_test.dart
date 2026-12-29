/// Replays the language-neutral fixtures in `fixtures/behaviour`: a scenario,
/// actions, and the exact events, state or rejection each one must give.
library;

import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'support.dart';

void main() {
  const directory = 'test/fixtures/behaviour';
  final files = Directory(directory).listSync().whereType<File>().toList()
    ..sort((a, b) => a.path.compareTo(b.path));

  test('there are fixtures', () => expect(files, isNotEmpty));

  for (final file in files) {
    test(file.uri.pathSegments.last, () {
      final fixture = readJson(file.path);
      final engine = engineFor(
        readJson('$directory/${fixture['scenario']! as String}'),
      );

      void check(StepResult result, Map<String, Object?> expected, int step) {
        expect(
          result.rejection?.name,
          expected['rejection'],
          reason: 'step $step',
        );
        if (expected['rejection'] != null) return;
        expect(
          [for (final e in result.events) e.toJson()],
          expected['events'],
          reason: 'step $step',
        );
        expect(result.state.toJson(), expected['state'], reason: 'step $step');
      }

      var state = engine.start().state;
      check(engine.start(), fixture['start']! as Map<String, Object?>, 0);
      final steps = (fixture['steps']! as List<Object?>)
          .cast<Map<String, Object?>>();
      for (final (i, step) in steps.indexed) {
        final result = engine.reduce(
          state,
          GameAction.fromJson(step['action']),
        );
        if (step['rejection'] != null) expect(result.state, same(state));
        check(result, step, i + 1);
        state = result.state;
      }
    });
  }
}
