import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/proof/benchmark_stats.dart';
import 'package:game_app/proof/platform_info.dart';
import 'package:game_app/proof/report.dart';

import 'support.dart';

/// Window start: the first frame's timestamp, one refresh after its vsync.
const _t0 = 5000000;

/// A run whose frames begin on the given refreshes (0 is the first) of a
/// display at [hz]. All begun frames report timings unless [dropped].
BenchmarkRun run({
  int hz = 60,
  Iterable<int>? refreshes,
  Set<int> dropped = const {},
  int workUs = 9000,
  List<double>? refreshRates,
}) {
  final slots = (refreshes ?? Iterable<int>.generate(30 * hz)).toList();
  int at(int refresh) => _t0 + (refresh * 1e6 / hz).round();
  return BenchmarkRun(
    delivered: [
      for (var i = 0; i < slots.length; i++)
        if (!dropped.contains(i))
          FrameSample(
            // Not consecutive, as in the real engine.
            frameNumber: 10 + 2 * i,
            vsyncStartUs: at(slots[i]),
            buildUs: workUs,
            rasterUs: workUs,
            totalUs: 24000,
          ),
    ],
    begun: {for (var i = 0; i < slots.length; i++) 10 + 2 * i},
    windowStartUs: at(1),
    windowEndUs: at(30 * hz + 1),
    refreshRates: refreshRates ?? [hz.toDouble(), hz.toDouble()],
  );
}

/// A full 30 s at [hz] with frame [i] starting `offsetUs(i)` away from its
/// refresh.
BenchmarkRun shifted(int hz, int Function(int i) offsetUs) {
  final base = run(hz: hz);
  return BenchmarkRun(
    delivered: [
      for (final (i, f) in base.delivered.indexed)
        FrameSample(
          frameNumber: f.frameNumber,
          vsyncStartUs: f.vsyncStartUs + offsetUs(i),
          buildUs: f.buildUs,
          rasterUs: f.rasterUs,
          totalUs: f.totalUs,
        ),
    ],
    begun: base.begun,
    windowStartUs: base.windowStartUs,
    windowEndUs: base.windowEndUs,
    refreshRates: base.refreshRates,
  );
}

const _goodStarts = [
  ColdStartAttempt(1000),
  ColdStartAttempt(1100),
  ColdStartAttempt(1200),
  ColdStartAttempt(1300),
  ColdStartAttempt(1400),
];

String report(
  BenchmarkRun data, {
  DeviceInfo device = testDevice,
  String buildMode = 'release',
  String commit = testSha,
  int? pssKb = 1000,
  List<ColdStartAttempt> coldStarts = _goodStarts,
  Preparation preparation = const Preparation(
    tapToWindowUs: 4000,
    rebuiltList: false,
  ),
}) => buildReport(
  run: data,
  preparation: preparation,
  device: device,
  store: 'mock',
  buildMode: buildMode,
  commit: commit,
  pssKb: pssKb,
  coldStarts: coldStarts,
);

Matcher hasResult(String label) => contains('Result of this run: $label');

void main() {
  test('thresholds are strictly greater than', () {
    final stats = DurationStats.from([16700, 16701, 33000, 33001, 100000]);
    expect(stats.over16, 4);
    expect(stats.over33, 2);
    expect(stats.over100, 0);
    expect(stats.worstUs, 100000);
    expect(DurationStats.from([100001]).over100, 1);
  });

  test('work time is the larger of build and raster', () {
    const a = FrameSample(
      frameNumber: 1,
      vsyncStartUs: 0,
      buildUs: 3,
      rasterUs: 9,
      totalUs: 20,
    );
    expect(a.workUs, 9);
  });

  test('a clean 60 Hz run passes, pipeline waiting and all', () {
    final text = report(run());
    expect(text, hasResult('PASS'));
    expect(text, contains('lost refreshes: 0 of 1800, 0.00%'));
    expect(text, contains('Commit: $testSha'));
    expect(text, contains('Cold start median: 1200 ms of 5'));
  });

  test('a single 1 ms frame is invalid, not a pass', () {
    final text = report(run(refreshes: [0], workUs: 1000));
    expect(text, hasResult('INVALID'));
    expect(text, contains('cover less than 95%'));
    expect(text, isNot(contains('(limit 5%) PASS')));
  });

  test('one big gap in fast frames fails', () {
    final data = run(
      refreshes: Iterable<int>.generate(1800).where((i) => i < 500 || i > 506),
    );
    final cadence = CadenceStats.of(data)!;
    expect(cadence.lost, 7);
    expect(cadence.bigGaps, 1);
    expect(cadence.worstGapUs, greaterThan(Limits.maxGapUs));
    final text = report(data);
    expect(text, hasResult('FAIL'));
    expect(text, contains('- worst gap'));
  });

  test('fast frames at half cadence fail on lost refreshes only', () {
    final data = run(refreshes: Iterable.generate(900, (i) => 2 * i));
    final cadence = CadenceStats.of(data)!;
    expect(cadence.lost, 900);
    expect(cadence.bigGaps, 0);
    final text = report(data);
    expect(text, hasResult('FAIL'));
    expect(text, contains('- lost refreshes'));
  });

  test('gaps losing two refreshes are limited to 1%', () {
    // Two skipped refreshes after every 50th frame.
    final data = run(
      refreshes: Iterable<int>.generate(1800)
          .where((i) => i % 50 != 10 && i % 50 != 11),
    );
    final cadence = CadenceStats.of(data)!;
    expect(cadence.bigGapShare, greaterThan(Limits.maxBigGapShare));
    expect(cadence.lostShare, lessThan(Limits.maxLostShare));
    expect(report(data), hasResult('FAIL'));
  });

  test('frames missing at the edges count', () {
    final cadence = CadenceStats.of(
      run(refreshes: Iterable.generate(1780, (i) => i + 10)),
    )!;
    expect(cadence.lost, 20);
    expect(cadence.bigGaps, 2);
    expect(cadence.worstGapUs, greaterThan(Limits.maxGapUs));
    // Missing enough of the window makes the sample incomplete.
    final short = report(run(refreshes: Iterable.generate(1500, (i) => i)));
    expect(short, hasResult('INVALID'));
  });

  test('90 Hz arithmetic', () {
    final clean = CadenceStats.of(run(hz: 90))!;
    expect(clean.expected, 2700);
    expect(clean.lost, 0);
    final half = CadenceStats.of(
      run(hz: 90, refreshes: Iterable.generate(1350, (i) => 2 * i)),
    )!;
    expect(half.lost, 1350);
    // 60 frames a second on a 90 Hz display loses one refresh in three.
    final sixty = CadenceStats.of(
      run(
        hz: 90,
        refreshes: Iterable<int>.generate(2700).where((i) => i % 3 != 2),
      ),
    )!;
    expect(sixty.lost, 900);
  });

  test('duplicate, out-of-order and unknown frames are invalid', () {
    final good = run();
    BenchmarkRun withExtra(FrameSample extra) => BenchmarkRun(
      delivered: [
        ...good.delivered.take(100),
        extra,
        ...good.delivered.skip(100),
      ],
      begun: good.begun,
      windowStartUs: good.windowStartUs,
      windowEndUs: good.windowEndUs,
      refreshRates: good.refreshRates,
    );
    expect(
      invalidReasons(withExtra(good.delivered[99])),
      contains('duplicate or out-of-order frames'),
    );
    expect(
      invalidReasons(withExtra(good.delivered[5])),
      contains('duplicate or out-of-order frames'),
    );
    const unknown = FrameSample(
      frameNumber: -1,
      vsyncStartUs: _t0,
      buildUs: 1,
      rasterUs: 1,
      totalUs: 1,
    );
    expect(
      invalidReasons(withExtra(unknown)),
      contains('unknown frame number'),
    );
  });

  test('more than 5% of begun frames without timings is invalid', () {
    Set<int> every(int n) => {for (var i = n; i < 1799; i += n) i};
    expect(invalidReasons(run(dropped: every(25))), isEmpty);
    final data = run(dropped: every(15));
    expect(invalidReasons(data).single, contains('timings missing for 119'));
    expect(report(data), hasResult('INVALID'));
  });

  test('timings of frames outside the window are ignored', () {
    final good = run();
    final data = BenchmarkRun(
      delivered: [
        const FrameSample(
          frameNumber: 1,
          vsyncStartUs: 0,
          buildUs: 500000,
          rasterUs: 1,
          totalUs: 1,
        ),
        ...good.delivered,
      ],
      begun: good.begun,
      windowStartUs: good.windowStartUs,
      windowEndUs: good.windowEndUs,
      refreshRates: good.refreshRates,
    );
    expect(report(data), hasResult('PASS'));
  });

  test('only an eligible phone and build can pass', () {
    final cases = <String, String>{
      'debug': report(run(), buildMode: 'debug'),
      'emulator': report(run(), device: device(isEmulator: true)),
      'API 34': report(run(), device: device(sdkInt: 34)),
      'more than 2 GiB': report(
        run(),
        device: device(totalMemoryBytes: 4000000000),
      ),
      'x86': report(run(), device: device(abi: 'x86')),
      'unknown commit SHA': report(run(), commit: ''),
      'unknown if emulator': report(run(), device: device(isEmulator: null)),
    };
    for (final entry in cases.entries) {
      expect(entry.value, hasResult('NOT ELIGIBLE'), reason: entry.key);
      expect(entry.value, contains(entry.key), reason: entry.key);
      expect(entry.value, contains('lost refreshes: 0 of 1800'));
    }
    final edge = device(sdkInt: 24, totalMemoryBytes: 2147483648);
    expect(report(run(), device: edge), hasResult('PASS'));
  });

  test('invalid beats not eligible, which beats fail', () {
    expect(
      report(run(refreshes: [0]), buildMode: 'debug'),
      hasResult('INVALID'),
    );
    expect(
      report(run(workUs: 200000), buildMode: 'debug'),
      hasResult('NOT ELIGIBLE'),
    );
  });

  test('unknown refresh rate, no frames or no PSS is N/A', () {
    final noRate = report(run(refreshRates: const []));
    expect(noRate, hasResult('N/A'));
    expect(noRate, contains('Refresh rate: unavailable'));
    expect(report(run(), pssKb: null), hasResult('N/A'));
    const empty = BenchmarkRun(
      delivered: [],
      begun: {},
      windowStartUs: null,
      windowEndUs: null,
      refreshRates: [60],
    );
    final text = report(empty);
    expect(text, hasResult('N/A'));
    expect(text, contains('Frames counted: 0'));
  });

  test('cold start needs five certain attempts', () {
    Verdict of(List<ColdStartAttempt> a) => ColdStartSummary(a).verdict;
    const slow = ColdStartAttempt(3001);
    const uncertain = ColdStartAttempt(100, certain: false);
    expect(of(const []), Verdict.unavailable);
    expect(of(_goodStarts.sublist(1)), Verdict.unavailable);
    expect(of(_goodStarts), Verdict.pass);
    expect(of(List.filled(5, const ColdStartAttempt(3000))), Verdict.pass);
    expect(of(List.filled(5, slow)), Verdict.fail);
    expect(of([..._goodStarts.sublist(1), uncertain]), Verdict.unavailable);
    // Only the last five count.
    expect(of([uncertain, ..._goodStarts]), Verdict.pass);
    expect(report(run(), coldStarts: List.filled(5, slow)), hasResult('FAIL'));
    final text = report(run(), coldStarts: const [uncertain]);
    expect(text, hasResult('N/A'));
    expect(text, contains('100 ms (uncertain)'));
  });

  test('memory limit', () {
    expect(report(run(), pssKb: 244140), hasResult('PASS'));
    expect(report(run(), pssKb: 244141), hasResult('FAIL'));
  });

  // Gap jitter of up to twice the offset: 8 ms at 60 Hz and 4 ms at 90 Hz,
  // both below half a refresh.
  for (final (hz, offset) in [(60, 2000), (60, 4000), (90, 2000)]) {
    test('a healthy $hz Hz run with ${offset ~/ 1000} ms jitter passes', () {
      final pattern = [0, offset, -offset, offset ~/ 2, -offset ~/ 2];
      final data = shifted(hz, (i) => pattern[i % pattern.length]);
      final cadence = CadenceStats.of(data)!;
      expect(cadence.lost, 0);
      expect(cadence.expected, 30 * hz);
      expect(report(data), hasResult('PASS'));
    });
  }

  // 1.5 refreshes is 25000 us at 60 Hz and 16666.7 us at 90 Hz.
  for (final (hz, below, above) in [(60, 24999, 25000), (90, 16666, 16667)]) {
    test('a gap loses a refresh from 1.5 refreshes at $hz Hz', () {
      CadenceStats withGap(int gapUs) {
        final frames = run(hz: hz).delivered;
        final late = frames[99].vsyncStartUs + gapUs - frames[100].vsyncStartUs;
        return CadenceStats.of(shifted(hz, (i) => i == 100 ? late : 0))!;
      }

      expect(withGap(below).lost, 0);
      expect(withGap(above).lost, 1);
      expect(withGap(above).lostShare, 1 / (30 * hz));
      expect(withGap(above).bigGaps, 0);
    });
  }

  test('a change of refresh rate is invalid', () {
    for (final rates in [
      [60.0, 90.0],
      [90.0, 60.0, 90.0],
    ]) {
      final text = report(run(refreshRates: rates));
      expect(text, hasResult('INVALID'));
      expect(text, contains('refresh rate changed during the run'));
      expect(text, isNot(contains('(limit 5%) PASS')));
    }
    final steady = run(refreshRates: const [60, 60.0001, 60]);
    expect(report(steady), hasResult('PASS'));
  });

  test('the report says where the worst frame and gap were', () {
    final base = run(
      refreshes: Iterable<int>.generate(1800).where((i) => i < 500 || i > 506),
    );
    FrameSample slow(
      FrameSample s, {
      int? buildUs,
      int? rasterUs,
      int? totalUs,
    }) => FrameSample(
      frameNumber: s.frameNumber,
      vsyncStartUs: s.vsyncStartUs,
      buildUs: buildUs ?? s.buildUs,
      rasterUs: rasterUs ?? s.rasterUs,
      totalUs: totalUs ?? s.totalUs,
    );
    final frames = [...base.delivered];
    // The larger of build and raster decides, not their sum.
    frames[10] = slow(frames[10], buildUs: 40000, rasterUs: 39000);
    frames[60] = slow(frames[60], rasterUs: 50000, totalUs: 61000);
    // Another frame waited longest between its two threads.
    frames[700] = slow(frames[700], totalUs: 90000);
    final text = report(
      BenchmarkRun(
        delivered: frames,
        begun: base.begun,
        windowStartUs: base.windowStartUs,
        windowEndUs: base.windowEndUs,
        refreshRates: base.refreshRates,
      ),
    );
    expect(
      text,
      contains(
        'worst frame by build/raster: frame 61 of 1793, '
        '1000.0 ms into the window, '
        'build 9.0 ms, raster 50.0 ms, total 61.0 ms\n',
      ),
    );
    expect(
      text,
      contains(
        'worst frame by total span: frame 701 of 1793, '
        '11783.3 ms into the window, '
        'build 9.0 ms, raster 9.0 ms, total 90.0 ms\n',
      ),
    );
    expect(
      text,
      contains(
        'worst gap at: between frames 500 and 501, '
        'from 8316.7 ms into the window',
      ),
    );
  });

  test('preparation is reported and judged by nothing', () {
    const slow = Preparation(
      tapToWindowUs: 450000,
      rebuiltList: true,
      rebuild: FrameSample(
        frameNumber: 1,
        vsyncStartUs: 0,
        buildUs: 300000,
        rasterUs: 120000,
        totalUs: 430000,
      ),
    );
    const before = 'Before the window (outside it and every verdict): ';
    final fresh = report(run());
    final rebuilt = report(run(), preparation: slow);
    expect(
      fresh,
      contains('${before}4.0 ms from the tap on Start; no list was rebuilt\n'),
    );
    expect(
      rebuilt,
      contains(
        '${before}450.0 ms from the tap on Start; '
        'list rebuilt, that frame: build 300.0 ms, raster 120.0 ms\n',
      ),
    );
    expect(rebuilt, hasResult('PASS'));
    List<String> others(String text) => [
      for (final line in text.split('\n'))
        if (!line.startsWith(before)) line,
    ];
    expect(others(rebuilt), others(fresh));

    final untimed = report(
      run(),
      preparation: const Preparation(tapToWindowUs: null, rebuiltList: true),
    );
    expect(
      untimed,
      contains(
        '${before}time unavailable from the tap on Start; '
        'list rebuilt, that frame: times unavailable\n',
      ),
    );
  });

  test('a worst gap at either edge of the window is named', () {
    final late = report(run(refreshes: Iterable<int>.generate(1800).skip(30)));
    expect(late, contains('worst gap at: before frame 1, from 0.0 ms'));
    final early = report(run(refreshes: Iterable<int>.generate(1770)));
    expect(
      early,
      contains('worst gap at: after frame 1770, to the window end'),
    );
  });

  test('without a refresh rate only the frame number places the worst', () {
    final base = run();
    final text = report(
      BenchmarkRun(
        delivered: base.delivered,
        begun: base.begun,
        windowStartUs: base.windowStartUs,
        windowEndUs: base.windowEndUs,
        refreshRates: const [],
      ),
    );
    for (final by in ['build/raster', 'total span']) {
      expect(
        text,
        contains('worst frame by $by: frame 1 of 1800, time unavailable'),
      );
    }
    expect(text, contains('worst gap at: unavailable'));
  });

  test('the report asks for the model and advertised RAM', () {
    final text = report(run());
    expect(text, contains('Usable memory (Android totalMem): 2000.0 MB'));
    expect(text, contains('exact phone model and advertised RAM'));
  });
}
