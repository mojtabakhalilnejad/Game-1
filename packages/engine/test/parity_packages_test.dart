/// The loader and the validator accept the same packages.
///
/// The validator proves more (texts, reachability, solvability); the codes it
/// alone may report are listed in `fixtures/packages.json`.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'parity_support.dart';
import 'support.dart';

/// `["set", path, value]` and `["del", path]`, as `parity.py` applies them.
Object? applyOps(Object? package, List<Object?> ops) {
  var result = jsonDecode(jsonEncode(package));
  for (final op in ops.cast<List<Object?>>()) {
    final path = op[1]! as List<Object?>;
    final value = op.length > 2 ? jsonDecode(jsonEncode(op[2])) : null;
    if (path.isEmpty) {
      result = value;
      continue;
    }
    Object? target = result;
    for (final step in path.take(path.length - 1)) {
      target = step is int
          ? (target! as List<Object?>)[step]
          : (target! as Map<String, Object?>)[step! as String];
    }
    final last = path.last;
    if (target is List<Object?>) {
      final index = last! as int;
      if (op[0] == 'del') {
        target.removeAt(index);
      } else if (index == target.length) {
        target.add(value);
      } else {
        target[index] = value;
      }
    } else {
      final map = target! as Map<String, Object?>;
      if (op[0] == 'del') {
        map.remove(last);
      } else {
        map[last! as String] = value;
      }
    }
  }
  return result;
}

/// The engine, or why the package is refused.
(Engine?, ScenarioError?) load(Object? package) {
  try {
    return (Engine(parseScenario(jsonEncode(package))), null);
  } on ScenarioException catch (e) {
    return (null, e.error);
  }
}

void main() {
  final shared = readJson('test/fixtures/packages.json');
  final base = readJson('test/fixtures/${shared['base']}');
  final analysisOnly = (shared['analysis_only']! as List<Object?>).toSet();

  group('shared packages', () {
    for (final item
        in (shared['cases']! as List<Object?>).cast<Map<String, Object?>>()) {
      test('${item['name']}', () {
        final (engine, error) = load(
          applyOps(base, item['ops']! as List<Object?>),
        );
        expect(error?.name ?? 'ok', item['engine']);
        // The validator's side of this expectation is tested in Python.
        final structural = (item['validator']! as List<Object?>)
            .toSet()
            .difference(analysisOnly);
        if (engine != null) expect(structural, isEmpty);

        if (item['actions'] case final List<Object?> actions) {
          var state = engine!.start().state;
          Rejection? rejection;
          for (final action in actions) {
            final step = engine.reduce(state, GameAction.fromJson(action));
            state = step.state;
            rejection = step.rejection;
          }
          expect(rejection?.name, item['rejection']);

          if (item['score'] case final int total) {
            var game = Playthrough.start(engine);
            for (final action in actions) {
              game = advance(game, GameAction.fromJson(action));
            }
            expect((scoreOf(game) as Scored).total, total);
          }
        }
      });
    }
  });

  test('every damaged copy of the fixture gets the same verdict', () {
    final output =
        runParity([
              'mutations',
              'packages/engine/test/fixtures/${shared['base']}',
            ])!
            as Map<String, Object?>;
    final bases = output['bases']! as Map<String, Object?>;
    final mutations = (output['mutations']! as List<Object?>)
        .cast<Map<String, Object?>>();
    final disagreements = <String>[];
    var accepted = 0;
    for (final item in mutations) {
      final codes = (item['validator']! as List<Object?>).toSet();
      final Engine? engine;
      final ScenarioError? error;
      try {
        (engine, error) = load(
          applyOps(bases[item['base']], item['ops']! as List<Object?>),
        );
      } catch (e) {
        disagreements.add('${item['name']}: the loader threw $e');
        continue;
      }
      if (engine != null) accepted++;
      final structural = codes.difference(analysisOnly);
      final agree = switch (error) {
        null => structural.isEmpty,
        // Cannot start: the validator reports it as a problem of play.
        ScenarioError.cannotStart => codes.isNotEmpty,
        _ => structural.isNotEmpty,
      };
      if (!agree || codes.any((c) => '$c'.startsWith('CRASH'))) {
        disagreements.add(
          '${item['name']}: loader ${error?.name ?? 'accepts'}, '
          'validator $codes',
        );
      }
    }
    stdout.writeln(
      'parity packages: ${mutations.length} damaged copies, '
      'loader accepts $accepted',
    );
    expect(mutations.length, greaterThan(3000));
    expect(disagreements, isEmpty);
  }, timeout: const Timeout.factor(4));
}
