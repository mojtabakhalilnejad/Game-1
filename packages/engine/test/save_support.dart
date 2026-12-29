/// Shared by the tests of saving and restoring.
library;

import 'dart:convert';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/src/save.dart' show crc32;
import 'package:test/test.dart';

import 'support.dart';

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
