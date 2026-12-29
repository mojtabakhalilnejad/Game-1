/// The one rule for comparing a code answer with a package's solutions. It is
/// written out in docs/scenario-authoring.md, repeated by the validator and
/// pinned for both by `test/fixtures/code_normalisation.json`.
library;

/// Longest answer or solution, in Unicode code points before normalising.
const maxCodeAnswerLength = 256;

/// Normalises [text]:
///
/// 1. ZWNJ, tatweel and bidirectional control marks are removed.
/// 2. Each run of white space becomes one space; none stays at either end.
/// 3. Arabic yeh and alef maksura become Persian yeh, Arabic kaf becomes keheh.
/// 4. `A` to `Z` become `a` to `z`. Other letters keep their case.
/// 5. If [digits] is set, Persian and Arabic digits become `0` to `9`.
String normalizeCode(String text, {required bool digits}) {
  final result = StringBuffer();
  var space = false;
  for (final point in text.runes) {
    if (_isIgnored(point)) continue;
    if (_isSpace(point)) {
      space = result.isNotEmpty;
      continue;
    }
    if (space) result.writeCharCode(0x20);
    space = false;
    result.writeCharCode(_fold(point, digits: digits));
  }
  return result.toString();
}

/// ZWNJ, tatweel, and the Unicode `Bidi_Control` characters.
bool _isIgnored(int c) =>
    c == 0x200C ||
    c == 0x0640 ||
    c == 0x061C ||
    c == 0x200E ||
    c == 0x200F ||
    (c >= 0x202A && c <= 0x202E) ||
    (c >= 0x2066 && c <= 0x2069);

/// The Unicode `White_Space` characters. Listed here because the trim functions
/// of different languages do not agree with each other.
bool _isSpace(int c) =>
    (c >= 0x0009 && c <= 0x000D) ||
    c == 0x0020 ||
    c == 0x0085 ||
    c == 0x00A0 ||
    c == 0x1680 ||
    (c >= 0x2000 && c <= 0x200A) ||
    c == 0x2028 ||
    c == 0x2029 ||
    c == 0x202F ||
    c == 0x205F ||
    c == 0x3000;

int _fold(int c, {required bool digits}) {
  if (c == 0x064A || c == 0x0649) return 0x06CC;
  if (c == 0x0643) return 0x06A9;
  if (c >= 0x41 && c <= 0x5A) return c + 0x20;
  if (digits) {
    for (final zero in const [0x06F0, 0x0660]) {
      if (c >= zero && c <= zero + 9) return 0x30 + c - zero;
    }
  }
  return c;
}
