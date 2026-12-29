/// `jsonDecode` silently keeps the last of two equal keys; packages may not
/// have any, as in the validator.
library;

import 'dart:convert';

/// The first object key used twice in one object, or null. [json] must already
/// have been accepted by [jsonDecode].
String? findDuplicateKey(String json) {
  // One entry per open object; arrays need none, as they hold no keys.
  final objects = <Set<String>>[];
  final colon = RegExp(r'[ \t\r\n]*:');
  for (var i = 0; i < json.length; i++) {
    switch (json[i]) {
      case '{':
        objects.add({});
      case '}':
        objects.removeLast();
      case '"':
        var end = i + 1;
        while (json[end] != '"') {
          end += json[end] == r'\' ? 2 : 1;
        }
        // In valid JSON a string is a key exactly when a colon follows.
        if (colon.matchAsPrefix(json, end + 1) != null) {
          // Decoded, so that "\u0061" and "a" are the same key.
          final key = jsonDecode(json.substring(i, end + 1)) as String;
          if (!objects.last.add(key)) return key;
        }
        i = end;
    }
  }
  return null;
}
