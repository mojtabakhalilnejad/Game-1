/// Bounds shared with the validator; both are pinned by
/// `test/fixtures/strict_json.json`.
library;

/// The largest integer every JSON implementation holds exactly, 2^53 - 1.
/// Package numbers and integer flags stay within plus or minus this.
const maxSafeInteger = 9007199254740991;

/// Objects and arrays inside each other in a package; the outermost counts.
const maxJsonDepth = 64;

/// Accepted actions one playthrough can hold. Many times what a case needs; it
/// bounds the time a hostile save can take to load.
const maxHistorySteps = 10000;

bool isSafeInteger(int value) =>
    value >= -maxSafeInteger && value <= maxSafeInteger;
