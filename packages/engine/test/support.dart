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

/// Applies an action that must be accepted, keeping the history.
Playthrough advance(Playthrough playthrough, GameAction action) {
  final turn = playthrough.apply(action);
  expect(turn.result.rejection, isNull, reason: '${action.toJson()}');
  return turn.playthrough;
}

List<String> historyOf(Playthrough playthrough) => [
  for (final step in playthrough.history) '$step',
];

/// The fixture with a detour from a repeatable option into the other thread:
/// `th_locked` (hub) and `th_open` (aside) take turns.
Map<String, Object?> interleavedPackage() {
  final package = basicPackage();
  final options = entry(package, 'nodes', 'n_hub')['options']! as List<Object?>;
  options.add({'id': 'opt_aside', 'text_key': 't.aside', 'next': 'n_aside'});
  (package['nodes']! as List<Object?>).add(<String, Object?>{
    'id': 'n_aside',
    'type': 'message',
    'thread': 'th_open',
    'from': 'fx_other',
    'text_key': 't.m2',
    'next': 'n_hub',
  });
  return package;
}

/// Repeated visits, both threads in turn, a hint and a wrong answer.
const interleavedRoute = <GameAction>[
  ...toHub,
  ChooseOption('opt_aside'),
  Continue(),
  ChooseOption('opt_code'),
  RequestHint(),
  SubmitCode('41'),
  SubmitCode('42'),
  ChooseOption('opt_aside'),
  Continue(),
  ...solveImage,
  ChooseOption('opt_image'),
  ChooseOption('opt_aside'),
  Continue(),
];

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
