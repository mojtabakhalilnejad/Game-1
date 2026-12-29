/// Timed lines in the device log that say how far a start got, in every flavor:
/// `STARTUP <step> <milliseconds since main> ms`. No story content.
library;

class StartupLog {
  /// The clock starts here, so make it first thing in `main`.
  StartupLog({this._write = _toDeviceLog}) {
    _watch.start();
  }

  final void Function(String) _write;
  final _watch = Stopwatch();

  /// Never throws: a log line is not worth a failed start.
  void mark(String step) {
    try {
      _write('STARTUP $step ${_watch.elapsedMilliseconds} ms');
    } catch (_) {}
  }

  /// Give it `WidgetsBinding.waitUntilFirstFrameRasterized`: rasterized, not
  /// only built, as a start can stall in between. Nothing waits for this.
  void markFirstFrame(Future<void> rasterized) {
    rasterized.then((_) => mark('first-frame'));
  }

  /// [load], with a line when the library is there or has failed.
  Future<T> Function() timed<T>(Future<T> Function() load) => () async {
    try {
      final loaded = await load();
      mark('library loaded');
      return loaded;
    } catch (_) {
      mark('library failed');
      rethrow;
    }
  };

  // print reaches logcat in release builds too, under the tag "flutter".
  // ignore: avoid_print
  static void _toDeviceLog(String line) => print(line);
}
