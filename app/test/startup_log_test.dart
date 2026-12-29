import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/startup_log.dart';

void main() {
  test('a line names the step and the milliseconds since main', () {
    final lines = <String>[];
    StartupLog(write: lines.add).mark('main');
    expect(lines.single, matches(r'^STARTUP main \d+ ms$'));
  });

  test('a failing log never fails the start', () async {
    final log = StartupLog(write: (_) => throw StateError('no log'));
    log.mark('main');
    expect(await log.timed(() async => 7)(), 7);
  });

  test('the loader gives the same result, with a line', () async {
    final lines = <String>[];
    final log = StartupLog(write: lines.add);
    expect(await log.timed(() async => 7)(), 7);
    final error = StateError('broken');
    await expectLater(
      log.timed<int>(() async => throw error)(),
      throwsA(same(error)),
    );
    expect(lines, [
      startsWith('STARTUP library loaded '),
      startsWith('STARTUP library failed '),
    ]);
  });

  test('the first frame is marked when rasterized, not before', () async {
    final lines = <String>[];
    final rasterized = Completer<void>();
    StartupLog(write: lines.add).markFirstFrame(rasterized.future);
    await pumpEventQueue();
    expect(lines, isEmpty);
    rasterized.complete();
    await pumpEventQueue();
    expect(lines.single, startsWith('STARTUP first-frame '));
  });
}
