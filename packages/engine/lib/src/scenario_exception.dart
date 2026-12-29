/// Why a package was refused.
enum ScenarioError {
  invalidJson,
  unsupportedSchemaVersion,
  unsupportedEngine,
  unknownType,
  unknownField,
  invalidValue,
  duplicateId,

  /// One JSON object has the same key twice.
  duplicateKey,
  missingReference,
  invalidPuzzle,
  flagType,
  cannotStart,
}

/// A package that cannot be loaded. Nothing from it is used.
class ScenarioException implements Exception {
  ScenarioException(this.error, this.path, this.message);

  final ScenarioError error;

  /// Where in the package the problem is, for example `nodes[3].next`.
  final String path;
  final String message;

  @override
  String toString() => 'ScenarioException(${error.name}) at $path: $message';
}
