/// The engine and the validator play alike: one case (case 1, or the folder in
/// `CASE_DIR`) and small random packages.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'parity_support.dart';
import 'support.dart';

/// Random packages with seeds from 0; to reproduce one, run
/// `python3 tools/validator/parity.py scenarios <seed> <seed + 1>`.
const seeds = 600;

void main() {
  test('the case has the same states and transitions in both', () {
    // An absolute CASE_DIR may lie outside this repository.
    final directory =
        Platform.environment['CASE_DIR'] ??
        Directory('$repositoryRoot/scenarios/nilan-folio').absolute.path;
    final json = File('$directory/case.json').readAsStringSync();
    final export = runParity(['graph', directory])! as Map<String, Object?>;
    expect(export['codes'], isEmpty);
    expect(export['narrow_codes'], isEmpty);
    final scenario = parseScenario(json);
    final compared = compareWith(() => Engine(scenario), scenario, export);
    expect(compared.refusals, isEmpty);
    expect(compared.deadEnds, 0);
    expect(compared.softlocks, 0);
    expect(compared.endings, scenario.endings.keys.toSet());
    if (scenario.scoring != null) expect(compared.fullMarks, isTrue);
    printOnFailure('$compared');
    stdout.writeln(
      'parity case: ${compared.states} states, '
      '${compared.transitions} transitions, '
      '${compared.endings.length} endings; validator: '
      '${export['validator_states']} states tracking everything, '
      '${export['narrow_states']} tracking what matters',
    );
  }, timeout: const Timeout.factor(4));

  test('random packages play the same in both', () {
    final generated =
        (runParity(['scenarios', '0', '$seeds'])! as List<Object?>)
            .cast<Map<String, Object?>>();
    var states = 0, transitions = 0, compared = 0;
    var stuck = 0, trapped = 0, finished = 0;
    var fullMarks = 0, noFullMarks = 0, bothRoutes = 0;
    final reasons = <String, int>{};
    for (final item in generated) {
      if (item['skipped'] == true) continue;
      final context = '(seed ${item['seed']})';
      final export = item['graph']! as Map<String, Object?>;
      final text = jsonEncode(item['case']);
      final Scenario scenario;
      try {
        scenario = parseScenario(text);
      } on ScenarioException catch (e) {
        fail('the loader refuses a generated package $context: $e');
      }
      final result = compareWith(
        () => Engine(scenario),
        scenario,
        export,
        context: context,
      );
      compared++;
      states += result.states;
      transitions += result.transitions;
      if (result.deadEnds > 0) stuck++;
      if (result.softlocks > 0) trapped++;
      if (result.endings.isNotEmpty) finished++;
      for (final reason in result.refusals) {
        reasons[reason] = (reasons[reason] ?? 0) + 1;
      }

      // What the validator reports agrees with what the engine did.
      final codes = (item['validator']! as List<Object?>)
          .cast<String>()
          .toSet();
      expect(
        (item['narrow_codes']! as List<Object?>).toSet(),
        (export['codes']! as List<Object?>).toSet(),
        reason:
            'the validator concludes more or less by tracking less $context',
      );
      final reported = {
        for (final code in codes)
          if (refusalCodes[code] case final rejection?) rejection.name,
      };
      expect(
        reported.containsAll(result.refusals),
        isTrue,
        reason: 'engine refused ${result.refusals}, validator $codes $context',
      );
      // It also explores past refusals, so only the first is certain.
      expect(
        reported.isEmpty,
        result.refusals.isEmpty,
        reason: 'validator $codes $context',
      );
      if (result.refusals.isEmpty) {
        expect(
          codes.contains('DEAD_END'),
          result.deadEnds > 0,
          reason: context,
        );
        expect(
          codes.contains('SOFTLOCK'),
          result.softlocks > 0,
          reason: context,
        );
        expect(
          codes.contains('ENDING_NEVER_REACHED'),
          result.endings.length < scenario.endings.length,
          reason: context,
        );
        if (scenario.scoring != null) {
          result.fullMarks ? fullMarks++ : noFullMarks++;
          if (result.reportedEnding && result.unreportedEnding) bothRoutes++;
          expect(
            codes.contains('SCORE_UNREACHABLE'),
            !result.fullMarks,
            reason: context,
          );
        }
      }
    }
    stdout.writeln(
      'parity random: $compared of $seeds packages, $states states, '
      '$transitions transitions; with endings $finished, dead ends $stuck, '
      'softlocks $trapped; refusals $reasons; '
      'full marks possible $fullMarks, not $noFullMarks; '
      'scored with and without a report $bothRoutes',
    );
    // The generator must keep producing every kind of case.
    expect(compared, greaterThan(seeds * 0.95));
    for (final rejection in refusalCodes.values) {
      expect(
        reasons[rejection.name] ?? 0,
        greaterThan(10),
        reason: rejection.name,
      );
    }
    expect(stuck, greaterThan(10));
    expect(trapped, greaterThan(10));
    expect(finished, greaterThan(100));
    expect(fullMarks, greaterThan(10));
    expect(noFullMarks, greaterThan(10));
    expect(bothRoutes, greaterThan(10));
  }, timeout: const Timeout.factor(4));
}
