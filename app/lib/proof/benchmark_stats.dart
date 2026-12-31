/// Pure benchmark logic and the ADR 0001 limits. No Flutter imports.
library;

import 'dart:math';

/// One frame. Times are in microseconds.
///
/// [workUs] is max(build, raster). The two threads work in parallel, so a frame
/// is late when either one needs more than a refresh. [totalUs], vsync start to
/// raster finish, also counts waiting between them and can pass 16.7 ms while
/// scrolling is perfectly smooth.
class FrameSample {
  const FrameSample({
    required this.frameNumber,
    required this.vsyncStartUs,
    required this.buildUs,
    required this.rasterUs,
    required this.totalUs,
  });

  /// The engine's frame number, or -1 if unknown. Numbers increase but are not
  /// consecutive: a vsync that begins no frame also uses one up.
  final int frameNumber;
  final int vsyncStartUs;
  final int buildUs;
  final int rasterUs;
  final int totalUs;

  int get workUs => buildUs > rasterUs ? buildUs : rasterUs;
}

/// What happened between the tap on Start and the measured window. It is
/// reported so that no work is hidden, and it enters no figure or verdict.
class Preparation {
  const Preparation({
    required this.tapToWindowUs,
    required this.rebuiltList,
    this.rebuild,
  });

  /// From the tap on Start to the first tick of the window, or null.
  final int? tapToWindowUs;

  /// Whether a new list was built, because the chat had been scrolled.
  final bool rebuiltList;

  /// The timing of the frame that built it, or null if none was reported.
  final FrameSample? rebuild;
}

/// What one automatic scroll recorded.
class BenchmarkRun {
  const BenchmarkRun({
    required this.delivered,
    required this.begun,
    required this.windowStartUs,
    required this.windowEndUs,
    required this.refreshRates,
  });

  /// Every timing the engine reported while collecting.
  final List<FrameSample> delivered;

  /// Numbers of the frames the engine began inside the window.
  final Set<int> begun;

  /// Frame timestamps (the vsync target time, one refresh after vsync start)
  /// of the first frame inside the window and the first frame after it.
  final int? windowStartUs;
  final int? windowEndUs;

  /// Display refresh rates seen from start to end: the rate at the start, one
  /// entry for every change Android reported, and the rate at the end. Empty
  /// means unknown.
  final List<double> refreshRates;

  /// The rate the cadence is judged against: the one at the start.
  double? get refreshRate => refreshRates.isEmpty ? null : refreshRates.first;

  /// The timings of the window. Unknown numbers are kept so they are noticed.
  List<FrameSample> get frames => [
    for (final s in delivered)
      if (s.frameNumber < 0 || begun.contains(s.frameNumber)) s,
  ];
}

/// Statistics over one duration per frame. "Over" means strictly greater.
class DurationStats {
  const DurationStats({
    required this.count,
    required this.over16,
    required this.over33,
    required this.over100,
    required this.worstUs,
  });

  factory DurationStats.from(Iterable<int> durationsUs) {
    var count = 0, over16 = 0, over33 = 0, over100 = 0, worst = 0;
    for (final us in durationsUs) {
      count++;
      if (us > Limits.frame16Us) over16++;
      if (us > Limits.frame33Us) over33++;
      if (us > Limits.frame100Us) over100++;
      if (us > worst) worst = us;
    }
    return DurationStats(
      count: count,
      over16: over16,
      over33: over33,
      over100: over100,
      worstUs: worst,
    );
  }

  final int count;
  final int over16;
  final int over33;
  final int over100;
  final int worstUs;

  double get share16 => count == 0 ? 0 : over16 / count;
  double get share33 => count == 0 ? 0 : over33 / count;
}

/// How steadily frames followed the display's refreshes, edges included.
///
/// Rounding and jitter: each gap is rounded to the nearest whole number of
/// refreshes (a half rounds up). A gap that differs from a whole number of
/// refreshes by less than half a refresh (8.33 ms at 60 Hz, 5.56 ms at 90 Hz)
/// therefore counts as that number: 1.5 refreshes or more loses one, 2.5 or
/// more loses two. There is no other tolerance. The time before the first frame
/// is not yet a gap between two frames, so it loses one from half a refresh.
///
/// [lostShare] is lost refreshes over [expected], the refreshes that fit in the
/// measured window, not over the number of frames.
class CadenceStats {
  const CadenceStats({
    required this.expected,
    required this.lost,
    required this.gaps,
    required this.bigGaps,
    required this.worstGapUs,
    required this.worstGapAt,
    required this.worstGapFromUs,
  });

  /// Null when it cannot be measured.
  static CadenceStats? of(BenchmarkRun run) {
    final hz = run.refreshRate;
    final frames = run.frames;
    final startTarget = run.windowStartUs;
    final endTarget = run.windowEndUs;
    if (hz == null ||
        hz <= 0 ||
        frames.isEmpty ||
        startTarget == null ||
        endTarget == null) {
      return null;
    }
    final periodUs = (1e6 / hz).round();
    final start = startTarget - periodUs;
    final end = endTarget - periodUs;
    int refreshes(int us) => (us * hz / 1e6).round();

    var lost = 0, gaps = 0, bigGaps = 0, worst = 0, worstAt = 0, worstFrom = 0;
    void add(int fromUs, int gapUs, int lostHere) {
      final n = max(0, lostHere);
      gaps++;
      lost += n;
      if (n >= Limits.bigGapLost) bigGaps++;
      if (gapUs > worst) {
        worst = gapUs;
        worstAt = gaps - 1;
        worstFrom = fromUs - start;
      }
    }

    // A frame is due at the window start itself, so nothing is subtracted.
    final lead = frames.first.vsyncStartUs - start;
    add(start, lead, refreshes(lead));
    for (var i = 1; i < frames.length; i++) {
      final gap = frames[i].vsyncStartUs - frames[i - 1].vsyncStartUs;
      add(frames[i - 1].vsyncStartUs, gap, refreshes(gap) - 1);
    }
    final tail = end - frames.last.vsyncStartUs;
    add(frames.last.vsyncStartUs, tail, refreshes(tail) - 1);

    return CadenceStats(
      expected: refreshes(end - start),
      lost: lost,
      gaps: gaps,
      bigGaps: bigGaps,
      worstGapUs: worst,
      worstGapAt: worstAt,
      worstGapFromUs: worstFrom,
    );
  }

  final int expected;
  final int lost;
  final int gaps;
  final int bigGaps;
  final int worstGapUs;

  /// Which gap was the first longest one: 0 is before the first frame, i is
  /// after the i-th frame, and the number of frames is up to the window end.
  final int worstGapAt;

  /// Where that gap began, from the window start.
  final int worstGapFromUs;

  double get lostShare => expected <= 0 ? 1 : lost / expected;
  double get bigGapShare => gaps == 0 ? 0 : bigGaps / gaps;
}

abstract final class Limits {
  static const windowUs = 30 * 1000 * 1000;

  static const frame16Us = 16700;
  static const frame33Us = 33000;
  static const frame100Us = 100000;
  static const maxShare16 = 0.05;
  static const maxShare33 = 0.01;

  /// Cadence: lost refreshes over expected, gaps losing [bigGapLost] or more
  /// over all gaps, and the longest gap.
  static const maxLostShare = 0.05;
  static const bigGapLost = 2;
  static const maxBigGapShare = 0.01;
  static const maxGapUs = 100000;

  /// Rates further apart than this are a change of refresh rate. Real modes
  /// (60, 90, 120 Hz) are far further apart.
  static const refreshRateToleranceHz = 0.5;

  /// Run validity.
  static const minSpanShare = 0.95;
  static const maxUndeliveredShare = 0.05;

  /// Eligible test phone. Memory is Android's usable total
  /// (MemoryInfo.totalMem), which is below the advertised RAM because the
  /// system keeps part for itself. So a 2 GB phone is under this ceiling, and a
  /// 3 GB phone would have to hide about 850 MB of it to get under.
  static const minSdk = 24;
  static const maxSdk = 27;
  static const maxTotalMemoryBytes = 2 * 1024 * 1024 * 1024;

  /// 1 MB is 1,000,000 bytes.
  static const maxPssBytes = 250 * 1000 * 1000;
  static const maxColdStartMs = 3000;
  static const coldStartRuns = 5;
}

/// Why the sample cannot be trusted. Empty means it can.
List<String> invalidReasons(BenchmarkRun run) {
  final frames = run.frames;
  final reasons = <String>[];
  final rates = run.refreshRates;
  if (rates.any(
    (r) => (r - rates.first).abs() > Limits.refreshRateToleranceHz,
  )) {
    final seen = {for (final r in rates) r.toStringAsFixed(1)}.join(', ');
    reasons.add('display refresh rate changed during the run ($seen Hz)');
  }
  if (run.begun.any((n) => n < 0) || frames.any((f) => f.frameNumber < 0)) {
    reasons.add('unknown frame number');
  }
  for (var i = 1; i < frames.length; i++) {
    if (frames[i].frameNumber <= frames[i - 1].frameNumber ||
        frames[i].vsyncStartUs <= frames[i - 1].vsyncStartUs) {
      reasons.add('duplicate or out-of-order frames');
      break;
    }
  }
  // With no frames at all there is no span to judge: that is N/A, not INVALID.
  if (frames.isNotEmpty &&
      frames.last.vsyncStartUs - frames.first.vsyncStartUs <
          Limits.windowUs * Limits.minSpanShare) {
    reasons.add('recorded frames cover less than 95% of the 30 s');
  }
  final begun = run.begun.where((n) => n >= 0).toSet();
  final arrived = {for (final f in frames) f.frameNumber};
  final missing = begun.difference(arrived).length;
  if (missing > begun.length * Limits.maxUndeliveredShare) {
    reasons.add('timings missing for $missing of ${begun.length} frames');
  }
  return reasons;
}

final _fullSha = RegExp(r'^[0-9a-f]{40}$');

bool isCommitSha(String sha) => _fullSha.hasMatch(sha);

/// Why this build or phone cannot decide ADR 0001. Unknown is not eligible.
List<String> ineligibleReasons({
  required String buildMode,
  required bool? isEmulator,
  required String? abi,
  required int? sdkInt,
  required int? totalMemoryBytes,
  required String commit,
}) => [
  if (buildMode != 'release') 'not a release build ($buildMode)',
  if (isEmulator != false)
    isEmulator == null ? 'unknown if emulator' : 'emulator',
  if (abi == null || !abi.startsWith('arm'))
    'not an arm device (${abi ?? 'unknown'})',
  if (sdkInt == null || sdkInt < Limits.minSdk || sdkInt > Limits.maxSdk)
    'not Android 7.0 to 8.1 (API ${sdkInt ?? 'unknown'})',
  if (totalMemoryBytes == null || totalMemoryBytes > Limits.maxTotalMemoryBytes)
    totalMemoryBytes == null
        ? 'unknown total memory'
        : 'more than 2 GiB usable memory',
  if (!isCommitSha(commit)) 'unknown commit SHA',
];

/// One recorded cold start. Not [certain] when the activity came so late after
/// the process that the start may not have been a plain launcher tap.
class ColdStartAttempt {
  const ColdStartAttempt(this.ms, {this.certain = true});

  final int ms;
  final bool certain;
}

/// The last [Limits.coldStartRuns] attempts of this build.
class ColdStartSummary {
  ColdStartSummary(List<ColdStartAttempt> attempts)
    : attempts = attempts.sublist(
        max(0, attempts.length - Limits.coldStartRuns),
      );

  final List<ColdStartAttempt> attempts;

  int? get medianMs {
    if (attempts.isEmpty) return null;
    final sorted = [for (final a in attempts) a.ms]..sort();
    final middle = sorted.length ~/ 2;
    return sorted.length.isOdd
        ? sorted[middle]
        : (sorted[middle - 1] + sorted[middle]) ~/ 2;
  }

  Verdict get verdict => Verdict.of(
    attempts.length < Limits.coldStartRuns || attempts.any((a) => !a.certain)
        ? null
        : medianMs! <= Limits.maxColdStartMs,
  );
}

enum Verdict {
  pass('PASS'),
  fail('FAIL'),
  unavailable('N/A'),
  invalid('INVALID'),
  notEligible('NOT ELIGIBLE');

  const Verdict(this.label);
  final String label;

  static Verdict of(bool? ok) => ok == null ? unavailable : (ok ? pass : fail);
}

/// Verdicts of a single run. A missing measurement is never a pass.
class RunVerdicts {
  RunVerdicts({
    required DurationStats work,
    required CadenceStats? cadence,
    required int? pssKb,
    required ColdStartSummary coldStart,
    this.invalid = const [],
    this.ineligible = const [],
  }) {
    // Frame results of an invalid sample mean nothing, so none shows PASS.
    Verdict frame(bool? ok) =>
        invalid.isEmpty ? Verdict.of(ok) : Verdict.invalid;
    final none = work.count == 0;
    share16 = frame(none ? null : work.share16 <= Limits.maxShare16);
    share33 = frame(none ? null : work.share33 <= Limits.maxShare33);
    worst = frame(none ? null : work.over100 == 0);
    lost = frame(
      cadence == null ? null : cadence.lostShare <= Limits.maxLostShare,
    );
    bigGaps = frame(
      cadence == null ? null : cadence.bigGapShare <= Limits.maxBigGapShare,
    );
    worstGap = frame(
      cadence == null ? null : cadence.worstGapUs <= Limits.maxGapUs,
    );
    memory = Verdict.of(
      pssKb == null ? null : pssKb * 1024 <= Limits.maxPssBytes,
    );
    this.coldStart = coldStart.verdict;
  }

  final List<String> invalid;
  final List<String> ineligible;
  late final Verdict share16;
  late final Verdict share33;
  late final Verdict worst;
  late final Verdict lost;
  late final Verdict bigGaps;
  late final Verdict worstGap;
  late final Verdict memory;
  late final Verdict coldStart;

  Map<String, Verdict> get _checks => {
    'frames over 16.7 ms': share16,
    'frames over 33 ms': share33,
    'worst frame': worst,
    'lost refreshes': lost,
    'long gaps': bigGaps,
    'worst gap': worstGap,
    'memory': memory,
    'cold start': coldStart,
  };

  Verdict get overall {
    if (invalid.isNotEmpty) return Verdict.invalid;
    if (ineligible.isNotEmpty) return Verdict.notEligible;
    if (_checks.containsValue(Verdict.fail)) return Verdict.fail;
    if (_checks.containsValue(Verdict.unavailable)) return Verdict.unavailable;
    return Verdict.pass;
  }

  /// Why [overall] is what it is. Empty for a pass.
  List<String> get reasons {
    final result = overall;
    return switch (result) {
      Verdict.invalid => [...invalid, ...ineligible],
      Verdict.notEligible => ineligible,
      _ => [
        for (final check in _checks.entries)
          if (result != Verdict.pass && check.value == result) check.key,
      ],
    };
  }
}
