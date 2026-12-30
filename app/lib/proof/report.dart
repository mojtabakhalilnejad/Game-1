import 'package:flutter/foundation.dart';

import 'benchmark_stats.dart';
import 'platform_info.dart';

/// Marks report lines in the device log, read by tool/emulator_smoke.py.
const reportLogPrefix = 'BENCH|';

/// Writes the finished report to the device log, one line at a time. It holds
/// no personal data.
void logReport(String report) {
  for (final line in report.split('\n')) {
    debugPrint('$reportLogPrefix $line');
  }
  debugPrint('$reportLogPrefix END');
}

/// Builds the copyable plain-text report. It is in English so that it can be
/// pasted into an issue or a review unchanged.
String buildReport({
  required BenchmarkRun run,
  required Preparation preparation,
  required DeviceInfo device,
  required String? store,
  required String buildMode,
  required String commit,
  required int? pssKb,
  required List<ColdStartAttempt> coldStarts,
}) {
  final frames = run.frames;
  final total = DurationStats.from(frames.map((f) => f.totalUs));
  final work = DurationStats.from(frames.map((f) => f.workUs));
  final cadence = CadenceStats.of(run);
  final coldStart = ColdStartSummary(coldStarts);
  final verdicts = RunVerdicts(
    work: work,
    cadence: cadence,
    pssKb: pssKb,
    coldStart: coldStart,
    invalid: invalidReasons(run),
    ineligible: ineligibleReasons(
      buildMode: buildMode,
      isEmulator: device.isEmulator,
      abi: device.abi,
      sdkInt: device.sdkInt,
      totalMemoryBytes: device.totalMemoryBytes,
      commit: commit,
    ),
  );

  const na = 'unavailable';
  String ms(int us) => '${(us / 1000).toStringAsFixed(1)} ms';
  String pct(double share) => '${(share * 100).toStringAsFixed(2)}%';
  String mb(int? bytes) =>
      bytes == null ? na : '${(bytes / 1000000).toStringAsFixed(1)} MB';
  final rate = run.refreshRate;
  final hz = rate?.toStringAsFixed(1);
  final hasFrames = total.count > 0;
  final median = coldStart.medianMs;
  final emulator = device.isEmulator;

  // Positions count frames from 1 and time from the window start, which is one
  // refresh before the first frame timestamp, as in CadenceStats.
  String frameAt(int Function(FrameSample) duration, int worstUs) {
    if (!hasFrames) return na;
    final i = frames.indexWhere((f) => duration(f) == worstUs);
    final worst = frames[i];
    final start = run.windowStartUs;
    final from = rate == null || rate <= 0 || start == null
        ? null
        : worst.vsyncStartUs - (start - (1e6 / rate).round());
    return 'frame ${i + 1} of ${total.count}, '
        '${from == null ? 'time $na' : '${ms(from)} into the window'}, '
        'build ${ms(worst.buildUs)}, raster ${ms(worst.rasterUs)}, '
        'total ${ms(worst.totalUs)}';
  }

  final tap = preparation.tapToWindowUs;
  final rebuild = preparation.rebuild;
  final rebuilt = !preparation.rebuiltList
      ? 'no list was rebuilt'
      : 'list rebuilt, that frame: '
            '${rebuild == null ? 'times $na' : 'build ${ms(rebuild.buildUs)}, raster ${ms(rebuild.rasterUs)}'}';

  var worstGapAt = na;
  if (cadence != null) {
    final at = cadence.worstGapAt;
    final where = at == 0
        ? 'before frame 1'
        : at == total.count
        ? 'after frame $at, to the window end'
        : 'between frames $at and ${at + 1}';
    worstGapAt = '$where, from ${ms(cadence.worstGapFromUs)} into the window';
  }

  return [
    'Benchmark report (one run)',
    'Commit: ${isCommitSha(commit) ? commit : na}',
    'Store: ${store ?? na}',
    'Device: ${device.model ?? na}',
    'Emulator: ${emulator == null ? na : (emulator ? 'yes' : 'no')}',
    'ABI: ${device.abi ?? na}',
    'Android: ${device.androidVersion ?? na}',
    'OS build: ${device.osBuild ?? na}',
    'Usable memory (Android totalMem): ${mb(device.totalMemoryBytes)}',
    'Tester, please add: exact phone model and advertised RAM',
    'Build mode: $buildMode',
    if (buildMode == 'debug') 'WARNING: debug build, numbers mean nothing',
    'Refresh rate: ${hz == null ? na : '$hz Hz'}',
    'Frames counted: ${total.count}'
        '${rate == null ? '' : ' (a full 30 s at this rate is ${(rate * 30).round()})'}',
    'Frames begun by the engine: ${run.begun.length}',
    '',
    'Frame time, max(build, raster) (judged)',
    '  over 16.7 ms: ${hasFrames ? pct(work.share16) : na}'
        ' (limit 5%) ${verdicts.share16.label}',
    '  over 33 ms: ${hasFrames ? pct(work.share33) : na}'
        ' (limit 1%) ${verdicts.share33.label}',
    '  worst frame: ${hasFrames ? ms(work.worstUs) : na}'
        ' (limit 100 ms) ${verdicts.worst.label}',
    'Cadence, from vsync start times (judged)',
    '  lost refreshes: ${cadence == null ? na : '${cadence.lost} of ${cadence.expected}, ${pct(cadence.lostShare)}'}'
        ' (limit 5%) ${verdicts.lost.label}',
    '  gaps losing 2 or more: ${cadence == null ? na : pct(cadence.bigGapShare)}'
        ' (limit 1%) ${verdicts.bigGaps.label}',
    '  worst gap: ${cadence == null ? na : ms(cadence.worstGapUs)}'
        ' (limit 100 ms) ${verdicts.worstGap.label}',
    'Total span, vsync start to raster finish (information only)',
    '  over 16.7 ms: ${hasFrames ? pct(total.share16) : na}',
    '  over 33 ms: ${hasFrames ? pct(total.share33) : na}',
    '  worst frame: ${hasFrames ? ms(total.worstUs) : na}',
    'Where the worst was (information only)',
    '  worst frame by build/raster: ${frameAt((f) => f.workUs, work.worstUs)}',
    '  worst frame by total span: ${frameAt((f) => f.totalUs, total.worstUs)}',
    '  worst gap at: $worstGapAt',
    'Before the window (outside it and every verdict): '
        '${tap == null ? 'time $na' : ms(tap)} from the tap on Start; $rebuilt',
    '',
    'Total PSS after scroll: ${mb(pssKb == null ? null : pssKb * 1024)}'
        ' (limit 250 MB) ${verdicts.memory.label}',
    'Cold starts of this commit, last 5 (oldest first): '
        '${coldStart.attempts.isEmpty ? 'none' : coldStart.attempts.map((a) => '${a.ms} ms${a.certain ? '' : ' (uncertain)'}').join(', ')}',
    'Cold start median: ${median == null ? na : '$median ms'}'
        ' of ${coldStart.attempts.length}'
        ' (limit 3000 ms) ${verdicts.coldStart.label}',
    '',
    'Result of this run: ${verdicts.overall.label}',
    for (final reason in verdicts.reasons) '  - $reason',
  ].join('\n');
}
