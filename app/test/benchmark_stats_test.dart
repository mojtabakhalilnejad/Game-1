import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/benchmark_stats.dart';
import 'package:game_app/platform_info.dart';
import 'package:game_app/report.dart';

void main() {
  test('empty input has zero shares and is never a pass', () {
    final stats = DurationStats.from(const []);
    expect(stats.count, 0);
    expect(stats.share16, 0);
    expect(stats.share33, 0);
    expect(stats.worstUs, 0);
    final verdicts = RunVerdicts(work: stats, pssKb: null, coldStartMs: null);
    expect(verdicts.share16, Verdict.unavailable);
    expect(verdicts.worst, Verdict.unavailable);
    expect(verdicts.overall, Verdict.unavailable);
  });

  test('thresholds are strictly greater than', () {
    final stats = DurationStats.from([16700, 16701, 33000, 33001, 100000]);
    expect(stats.over16, 4);
    expect(stats.over33, 2);
    expect(stats.over100, 0);
    expect(stats.worstUs, 100000);
    expect(DurationStats.from([100001]).over100, 1);
  });

  test('work time is the larger of build and raster', () {
    const a = FrameSample(buildUs: 3, rasterUs: 9, totalUs: 20);
    const b = FrameSample(buildUs: 9, rasterUs: 3, totalUs: 20);
    expect(a.workUs, 9);
    expect(b.workUs, 9);
  });

  test('limits are inclusive', () {
    // Exactly 5% over 16.7 ms and 1% over 33 ms.
    final stats = DurationStats.from([
      ...List.filled(95, 1000),
      ...List.filled(4, 20000),
      40000,
    ]);
    final verdicts = RunVerdicts(
      work: stats,
      pssKb: 244140, // 249,999,360 bytes
      coldStartMs: 3000,
    );
    expect(verdicts.overall, Verdict.pass);
  });

  test('each limit can fail', () {
    final verdicts = RunVerdicts(
      work: DurationStats.from([100001]),
      pssKb: 244141,
      coldStartMs: 3001,
    );
    expect(verdicts.share16, Verdict.fail);
    expect(verdicts.share33, Verdict.fail);
    expect(verdicts.worst, Verdict.fail);
    expect(verdicts.memory, Verdict.fail);
    expect(verdicts.coldStart, Verdict.fail);
    expect(verdicts.overall, Verdict.fail);
  });

  test('pipeline waiting does not fail a smooth run', () {
    final report = buildReport(
      frames: List.filled(
        1800,
        const FrameSample(buildUs: 9000, rasterUs: 9000, totalUs: 24000),
      ),
      device: const DeviceInfo(refreshRate: 60),
      store: 'mock',
      buildMode: 'release',
      pssKb: 1000,
      coldStartMs: 1000,
    );
    expect(report, contains('Result of this run: PASS'));
    expect(report, contains('a full 30 s at this rate is 1800'));
  });

  test('report labels missing values and warns in debug', () {
    final report = buildReport(
      frames: const [],
      device: const DeviceInfo(),
      store: null,
      buildMode: 'debug',
      pssKb: null,
      coldStartMs: null,
    );
    expect(report, contains('numbers are INVALID'));
    expect(report, contains('Cold start: unavailable'));
    expect(report, contains('Frames counted: 0'));
    expect(report, contains('Result of this run: N/A'));
  });
}
