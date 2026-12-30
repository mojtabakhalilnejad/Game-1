import 'dart:convert';

import 'package:detective_engine/detective_engine.dart' show findDuplicateKey;

/// The only way to open a locked case so far.
const rewardedAdKind = 'rewarded_ad';

/// The version of `access.json`.
const accessVersion = 1;

/// Which bundled cases a build locks. From `access.json`, which belongs to the
/// build and not to a case package.
class AccessRules {
  const AccessRules(this.locked) : error = null;
  const AccessRules.invalid(String this.error) : locked = const {};

  /// No file: nothing is locked.
  static const open = AccessRules({});

  /// Case ids opened by a rewarded ad.
  final Set<String> locked;

  /// Why the file cannot be used. What it meant to lock is then unknown, so a
  /// case opens only if it was unlocked or played before.
  final String? error;

  /// Never throws. [caseIds] are the bundled cases; null [json] is no file.
  factory AccessRules.parse(String? json, Iterable<String> caseIds) {
    if (json == null) return open;
    try {
      final data = jsonDecode(json);
      if (findDuplicateKey(json) case final key?) {
        return AccessRules.invalid("the key '$key' is repeated");
      }
      if (data is! Map<String, Object?> ||
          data.length != 2 ||
          data['access_version'] is! int ||
          data['access_version'] != accessVersion ||
          data['locked'] is! Map<String, Object?>) {
        return const AccessRules.invalid('not an access file of version 1');
      }
      final known = caseIds.toSet();
      final entries = data['locked']! as Map<String, Object?>;
      for (final MapEntry(:key, :value) in entries.entries) {
        if (!known.contains(key)) {
          return AccessRules.invalid("'$key' is not a bundled case");
        }
        if (value != rewardedAdKind) {
          return AccessRules.invalid("unknown kind for '$key'");
        }
      }
      return AccessRules(Set.unmodifiable(entries.keys));
    } on FormatException catch (error) {
      return AccessRules.invalid(error.message);
    }
  }
}
