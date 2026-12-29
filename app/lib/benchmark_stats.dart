/// Pure frame statistics and the ADR 0001 limits. No Flutter imports.
library;

/// One frame, in microseconds.
///
/// [workUs] is max(build, raster), and the verdict uses it. The two threads work
/// in parallel, so a frame is late when either one needs more than a refresh.
/// [totalUs], vsync start to raster finish, also counts waiting between them and
/// can pass 16.7 ms while scrolling is perfectly smooth.
class FrameSample {
  const FrameSample({
    required this.buildUs,
    required this.rasterUs,
    required this.totalUs,
  });

  final int buildUs;
  final int rasterUs;
  final int totalUs;

  int get workUs => buildUs > rasterUs ? buildUs : rasterUs;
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

abstract final class Limits {
  static const frame16Us = 16700;
  static const frame33Us = 33000;
  static const frame100Us = 100000;
  static const maxShare16 = 0.05;
  static const maxShare33 = 0.01;

  /// 1 MB is 1,000,000 bytes.
  static const maxPssBytes = 250 * 1000 * 1000;
  static const maxColdStartMs = 3000;
}

enum Verdict {
  pass('PASS'),
  fail('FAIL'),
  unavailable('N/A');

  const Verdict(this.label);
  final String label;

  static Verdict of(bool? ok) => ok == null ? unavailable : (ok ? pass : fail);
}

/// Verdicts of a single run. A missing measurement is never a pass.
class RunVerdicts {
  RunVerdicts({
    required DurationStats work,
    required int? pssKb,
    required int? coldStartMs,
  }) : share16 = Verdict.of(
         work.count == 0 ? null : work.share16 <= Limits.maxShare16,
       ),
       share33 = Verdict.of(
         work.count == 0 ? null : work.share33 <= Limits.maxShare33,
       ),
       worst = Verdict.of(work.count == 0 ? null : work.over100 == 0),
       memory = Verdict.of(
         pssKb == null ? null : pssKb * 1024 <= Limits.maxPssBytes,
       ),
       coldStart = Verdict.of(
         coldStartMs == null ? null : coldStartMs <= Limits.maxColdStartMs,
       );

  final Verdict share16;
  final Verdict share33;
  final Verdict worst;
  final Verdict memory;
  final Verdict coldStart;

  Verdict get overall {
    final all = [share16, share33, worst, memory, coldStart];
    if (all.contains(Verdict.fail)) return Verdict.fail;
    if (all.contains(Verdict.unavailable)) return Verdict.unavailable;
    return Verdict.pass;
  }
}
