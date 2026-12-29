import 'benchmark_stats.dart';
import 'platform_info.dart';

/// Builds the copyable plain-text report. It is in English so that it can be
/// pasted into an issue or a review unchanged.
String buildReport({
  required List<FrameSample> frames,
  required DeviceInfo device,
  required String? store,
  required String buildMode,
  required int? pssKb,
  required int? coldStartMs,
}) {
  final total = DurationStats.from(frames.map((f) => f.totalUs));
  final work = DurationStats.from(frames.map((f) => f.workUs));
  final verdicts = RunVerdicts(
    work: work,
    pssKb: pssKb,
    coldStartMs: coldStartMs,
  );

  const na = 'unavailable';
  String ms(int us) => '${(us / 1000).toStringAsFixed(1)} ms';
  String pct(double share) => '${(share * 100).toStringAsFixed(2)}%';
  String mb(int? bytes) =>
      bytes == null ? na : '${(bytes / 1000000).toStringAsFixed(1)} MB';
  final hz = device.refreshRate?.toStringAsFixed(1);
  final hasFrames = total.count > 0;

  return [
    'Benchmark report (one run)',
    'Store: ${store ?? na}',
    'Device: ${device.model ?? na}',
    'Android: ${device.androidVersion ?? na}',
    'OS build: ${device.osBuild ?? na}',
    'Total memory: ${mb(device.totalMemoryBytes)}',
    'Build mode: $buildMode',
    if (buildMode == 'debug') 'WARNING: debug build, numbers are INVALID',
    'Refresh rate: ${hz == null ? na : '$hz Hz'}',
    'Frames counted: ${total.count}'
        '${device.refreshRate == null ? '' : ' (a full 30 s at this rate is ${(device.refreshRate! * 30).round()})'}',
    '',
    'Frame time, max(build, raster) (judged)',
    '  over 16.7 ms: ${hasFrames ? pct(work.share16) : na}'
        ' (limit 5%) ${verdicts.share16.label}',
    '  over 33 ms: ${hasFrames ? pct(work.share33) : na}'
        ' (limit 1%) ${verdicts.share33.label}',
    '  worst frame: ${hasFrames ? ms(work.worstUs) : na}'
        ' (limit 100 ms) ${verdicts.worst.label}',
    'Total span, vsync start to raster finish (information only)',
    '  over 16.7 ms: ${hasFrames ? pct(total.share16) : na}',
    '  over 33 ms: ${hasFrames ? pct(total.share33) : na}',
    '  worst frame: ${hasFrames ? ms(total.worstUs) : na}',
    '',
    'Total PSS after scroll: ${mb(pssKb == null ? null : pssKb * 1024)}'
        ' (limit 250 MB) ${verdicts.memory.label}',
    'Cold start: ${coldStartMs == null ? na : '$coldStartMs ms'}'
        ' (limit 3000 ms) ${verdicts.coldStart.label}',
    '',
    'Result of this run: ${verdicts.overall.label}',
    'ADR 0001 judges cold start on the median of 5 runs.',
  ].join('\n');
}
