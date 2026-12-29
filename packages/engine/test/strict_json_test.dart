/// Duplicate keys and the limits on depth and numbers. The vectors are also
/// read by the validator's tests, so both refuse the same texts.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'support.dart';

String verdict(String text) {
  try {
    parseScenario(text);
  } on ScenarioException catch (e) {
    if (e.error == ScenarioError.invalidJson) return 'invalid';
    if (e.error == ScenarioError.duplicateKey) return 'duplicate_key';
    if (e.message.startsWith('a number must be')) return 'number';
    if (e.message == 'nested too deeply') return 'too_deep';
  }
  return 'ok';
}

void main() {
  final vectors = (jsonDecode(
    File('test/fixtures/strict_json.json').readAsStringSync(),
  ) as List<Object?>).cast<Map<String, Object?>>();

  for (final v in vectors) {
    test(v['name']! as String, () {
      expect(verdict(v['text']! as String), v['verdict']);
    });
  }

  test('a package with a repeated key is refused', () {
    final text = jsonEncode(basicPackage());
    final twice = text.replaceFirst(
      '"next":"n_call"',
      r'"next":"n_hub","n\u0065xt":"n_call"',
    );
    expect(twice, isNot(text));
    expect(
      () => parseScenario(twice),
      throwsA(
        isA<ScenarioException>()
            .having((e) => e.error, 'error', ScenarioError.duplicateKey)
            .having((e) => e.message, 'message', contains("'next'")),
      ),
    );
  });

  test('a decoded package is held to the same limits', () {
    for (final number in [1.5, maxSafeInteger + 1]) {
      final package = basicPackage();
      entry(package, 'timeline', 'tl_one')['order'] = number;
      expect(
        () => scenarioFromMap(package),
        throwsA(isA<ScenarioException>()),
        reason: '$number',
      );
    }
  });

  test('conditions may nest up to the depth limit', () {
    // The leaf of the first branch case is the sixth level.
    Map<String, Object?> withNots(int count) {
      final package = basicPackage();
      Object condition = {'has_evidence': 'ev_one'};
      for (var i = 0; i < count; i++) {
        condition = {'not': condition};
      }
      final cases = entry(package, 'nodes', 'n_branch')['cases']!;
      ((cases as List<Object?>).first! as Map<String, Object?>)['when'] =
          condition;
      return package;
    }

    parseScenario(jsonEncode(withNots(maxJsonDepth - 6)));
    expect(verdict(jsonEncode(withNots(maxJsonDepth - 5))), 'too_deep');
  });
}
