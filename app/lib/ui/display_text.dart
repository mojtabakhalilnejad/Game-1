/// Display-only text fixes. Stored text is never changed.
library;

const _digit = '[0-9\u06F0-\u06F9]';
final _hyphenated = RegExp('$_digit+(?:-$_digit+)+');
final _strong = RegExp(r'[A-Za-z\u0621-\u064A\u066E-\u06D3]');

/// Wraps digit runs joined by hyphens (2026-12-29, a phone number) in
/// U+2066 ... U+2069 where the Unicode direction rules would reverse them:
/// after Persian or Arabic letters. After Latin letters they already read
/// correctly, and isolating them there would break the order.
String isolateDigitRuns(String text) => text.replaceAllMapped(_hyphenated, (m) {
  final before = text.substring(0, m.start);
  // Count of isolates still open here.
  var open = 0;
  for (final unit in before.codeUnits) {
    if (unit >= 0x2066 && unit <= 0x2068) open++;
    if (unit == 0x2069 && open > 0) open--;
  }
  final last = before.lastIndexOf(_strong);
  final afterPersian = last >= 0 && before.codeUnitAt(last) >= 0x0600;
  return open == 0 && afterPersian ? '\u2066${m[0]}\u2069' : m[0]!;
});

final _asciiDigit = RegExp('[0-9]');
final _arabicDigit = RegExp('[\u0660-\u0669]');

/// Every digit shown by the interface goes through this.
String toPersianDigits(String text) => text
    .replaceAllMapped(
      _asciiDigit,
      (m) => String.fromCharCode(0x06F0 + m[0]!.codeUnitAt(0) - 0x30),
    )
    .replaceAllMapped(
      _arabicDigit,
      (m) => String.fromCharCode(0x06F0 + m[0]!.codeUnitAt(0) - 0x0660),
    );

/// Direction of the first strong letter, so an English message keeps its
/// punctuation at the right end. Digits and punctuation are skipped.
bool startsLeftToRight(String text) {
  final strong = _strong.firstMatch(text);
  return strong != null && strong[0]!.codeUnitAt(0) < 0x0600;
}

/// Whether the first strong letter is Persian or Arabic. Unlike
/// [startsLeftToRight], text of digits alone counts as left to right.
bool startsRightToLeft(String text) {
  final strong = _strong.firstMatch(text);
  return strong != null && strong[0]!.codeUnitAt(0) >= 0x0600;
}

/// The phone's local day of an ISO 8601 time, in the Gregorian calendar, year
/// first and isolated so that it keeps its order. Null if it is not a time.
String? formatDay(String iso) {
  final time = DateTime.tryParse(iso)?.toLocal();
  if (time == null) return null;
  String two(int n) => '$n'.padLeft(2, '0');
  return '\u2066'
      '${toPersianDigits('${time.year}/${two(time.month)}/${two(time.day)}')}'
      '\u2069';
}
