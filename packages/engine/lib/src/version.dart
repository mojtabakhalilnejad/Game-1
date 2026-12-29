/// Compared against a package's `case.engine` range.
const engineVersion = '0.1.0';

/// The only scenario schema this engine reads.
const schemaVersion = '0.1.0';

final _versionPattern = RegExp(r'^\d+\.\d+\.\d+$');

/// Whether [text] is a `major.minor.patch` version.
bool isVersion(String text) => _versionPattern.hasMatch(text);

/// Compares two versions accepted by [isVersion].
int compareVersions(String a, String b) {
  final left = a.split('.').map(BigInt.parse).toList();
  final right = b.split('.').map(BigInt.parse).toList();
  for (var i = 0; i < 3; i++) {
    final result = left[i].compareTo(right[i]);
    if (result != 0) return result;
  }
  return 0;
}
