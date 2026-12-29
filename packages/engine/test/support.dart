import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

/// Tests run from `packages/engine`.
const repositoryRoot = '../..';

Map<String, Object?> readJson(String path) =>
    jsonDecode(File(path).readAsStringSync()) as Map<String, Object?>;

/// A fresh, editable copy of the neutral fixture package.
Map<String, Object?> basicPackage() =>
    readJson('test/fixtures/scenarios/basic.json');

/// The object with [id] in the package list [collection].
Map<String, Object?> entry(
  Map<String, Object?> package,
  String collection,
  String id,
) => (package[collection]! as List<Object?>)
    .cast<Map<String, Object?>>()
    .firstWhere((e) => e['id'] == id);

Engine engineFor(Map<String, Object?> package) =>
    Engine(scenarioFromMap(package));

/// Applies an action that must be accepted.
StepResult accept(Engine engine, GameState state, GameAction action) {
  final result = engine.reduce(state, action);
  expect(result.rejection, isNull, reason: '${action.toJson()} at $state');
  return result;
}

StepResult play(Engine engine, List<GameAction> actions) {
  var result = engine.start();
  for (final action in actions) {
    result = accept(engine, result.state, action);
  }
  return result;
}

/// From the start of the fixture to its hub.
const toHub = <GameAction>[Continue(), Continue()];
const solveCode = <GameAction>[ChooseOption('opt_code'), SubmitCode('42')];
const solveOrder = <GameAction>[
  ChooseOption('opt_order'),
  SubmitOrder(['it_b', 'it_c', 'it_a']),
];
const solveContra = <GameAction>[
  ChooseOption('opt_contra'),
  SubmitEvidence('ev_two'),
];
const solveImage = <GameAction>[
  ChooseOption('opt_image'),
  SubmitRegion('rg_c'),
];

/// From the start of the fixture to its accusation.
const toReport = <GameAction>[
  ...toHub,
  ...solveCode,
  ...solveOrder,
  ...solveContra,
  ...solveImage,
  ChooseOption('opt_done'),
];
