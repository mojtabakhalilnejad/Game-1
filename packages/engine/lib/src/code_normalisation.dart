/// How a code answer and the package's solutions are compared: surrounding
/// white space is ignored and, if [digits] is set, Persian (U+06F0 to U+06F9)
/// and Arabic (U+0660 to U+0669) digits count as Latin ones.
String normalizeCode(String text, {required bool digits}) {
  final trimmed = text.trim();
  if (!digits) return trimmed;
  return String.fromCharCodes(
    trimmed.codeUnits.map((unit) {
      for (final zero in const [0x06F0, 0x0660]) {
        if (unit >= zero && unit <= zero + 9) return 0x30 + unit - zero;
      }
      return unit;
    }),
  );
}
