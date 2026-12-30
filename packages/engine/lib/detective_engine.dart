/// Story-free rules engine for data-only case packages.
///
/// Pure Dart: no clock, randomness, network or file access. The same scenario
/// and action list always give the same states and events.
library;

export 'src/actions.dart';
export 'src/engine.dart';
export 'src/events.dart';
export 'src/limits.dart' show maxSafeInteger, maxJsonDepth, maxHistorySteps;
export 'src/loader.dart' show parseScenario, scenarioFromMap;
export 'src/playthrough.dart';
export 'src/record.dart';
export 'src/save.dart' hide crc32, signJson, readSigned;
export 'src/scenario.dart';
export 'src/scenario_exception.dart';
export 'src/score.dart';
export 'src/strict_json.dart' show findDuplicateKey;
export 'src/state.dart';
export 'src/code_normalisation.dart';
export 'src/version.dart' show engineVersion, schemaVersion;
