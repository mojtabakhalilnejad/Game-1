import 'dart:async';
import 'dart:ui' show FramePhase;

import 'package:flutter/foundation.dart';
import 'package:flutter/scheduler.dart';
import 'package:material_ui/material_ui.dart';

import 'benchmark_stats.dart';
import 'sample_bubble.dart';
import 'platform_info.dart';
import 'report.dart';
import 'report_screen.dart';
import 'sample_messages.dart';
import '../ui/strings.dart';
import '../ui/theme/theme.dart';

const benchmarkDuration = Duration(microseconds: Limits.windowUs);

/// Auto-scroll speed in logical pixels per second.
const benchmarkSpeed = 2500.0;

/// Release builds deliver frame timings about once a second.
const timingsFlushDelay = Duration(milliseconds: 1500);

String get _buildMode =>
    kReleaseMode ? 'release' : (kProfileMode ? 'profile' : 'debug');

class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key, required this.platform});

  final PlatformInfo platform;

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen>
    with SingleTickerProviderStateMixin, WidgetsBindingObserver {
  final _messages = generateMessages();
  final _scroll = ScrollController();
  late final Ticker _ticker = createTicker(_onTick);
  final _timings = <FrameTiming>[];
  bool _running = false;
  bool _collecting = false;
  Duration _lastTick = Duration.zero;
  double _direction = 1;
  final _begun = <int>{};
  int? _windowStartUs;
  int? _windowEndUs;
  bool _interrupted = false;

  /// Changes to replace the list with one at the newest message.
  int _list = 0;

  /// Changes when a run is abandoned, so its pending steps stop.
  int _run = 0;

  // Before the window, for the report only.
  final _sinceTap = Stopwatch();
  bool _rebuiltList = false;
  int? _rebuildNumber;
  FrameTiming? _rebuildTiming;
  bool _awaitingRebuild = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (!_running || state == AppLifecycleState.resumed) return;
    _run++;
    _ticker.stop();
    _stopAwaitingRebuild();
    _stopCollecting();
    unawaited(widget.platform.stopRefreshRateWatch());
    setState(() {
      _running = false;
      _interrupted = true;
    });
  }

  void _start() {
    // A second tap can arrive before the button is rebuilt as disabled.
    if (_running) return;
    // Jumping back to the newest message would lay out everything in between,
    // inside the measured window. A reader who scrolled gets a new list.
    final scrolled = _scroll.offset != 0;
    _sinceTap
      ..reset()
      ..start();
    _rebuiltList = scrolled;
    _rebuildNumber = null;
    _rebuildTiming = null;
    setState(() {
      _running = true;
      _interrupted = false;
      if (scrolled) _list++;
    });
    if (!scrolled) return _measure();
    // The new list is built in a frame of its own, before the window, so that
    // the run then starts as it does on a fresh screen.
    _awaitingRebuild = true;
    SchedulerBinding.instance.addTimingsCallback(_onRebuildTimings);
    final run = _run;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || run != _run) return;
      _rebuildNumber = PlatformDispatcher.instance.frameData.frameNumber;
      // Like the tap on a fresh screen, rebuild in the first measured frame.
      setState(() {});
      _measure();
    });
  }

  void _measure() {
    _timings.clear();
    _direction = 1;
    _lastTick = Duration.zero;
    _begun.clear();
    _windowStartUs = null;
    _windowEndUs = null;
    _collecting = true;
    unawaited(widget.platform.startRefreshRateWatch());
    SchedulerBinding.instance.addTimingsCallback(_onTimings);
    _ticker.start();
  }

  void _onTimings(List<FrameTiming> timings) => _timings.addAll(timings);

  /// Waits for the timing of the frame that built the new list. Separate from
  /// [_onTimings], so that the window collects exactly as without it.
  void _onRebuildTimings(List<FrameTiming> timings) {
    final number = _rebuildNumber;
    // An unknown number would match any other unknown frame.
    if (number == null || number < 0) return;
    for (final t in timings) {
      if (t.frameNumber != number) continue;
      _rebuildTiming = t;
      _stopAwaitingRebuild();
      return;
    }
  }

  void _stopAwaitingRebuild() {
    if (!_awaitingRebuild) return;
    _awaitingRebuild = false;
    SchedulerBinding.instance.removeTimingsCallback(_onRebuildTimings);
  }

  void _onTick(Duration elapsed) {
    final now =
        SchedulerBinding.instance.currentSystemFrameTimeStamp.inMicroseconds;
    if (elapsed >= benchmarkDuration) {
      _windowEndUs = now;
      _finish();
      return;
    }
    _windowStartUs ??= now;
    _sinceTap.stop();
    // Read after the frame: during the tick the engine still reports the
    // previous frame's number (dart:ui updates it after onBeginFrame).
    SchedulerBinding.instance.addPostFrameCallback(
      (_) => _begun.add(PlatformDispatcher.instance.frameData.frameNumber),
    );
    final seconds = (elapsed - _lastTick).inMicroseconds / 1e6;
    _lastTick = elapsed;
    final position = _scroll.position;
    var target = position.pixels + _direction * benchmarkSpeed * seconds;
    if (target >= position.maxScrollExtent) {
      target = position.maxScrollExtent;
      _direction = -1;
    } else if (target <= 0) {
      target = 0;
      _direction = 1;
    }
    _scroll.jumpTo(target);
  }

  Future<void> _finish() async {
    _ticker.stop();
    final run = _run;
    final platform = widget.platform;
    final refreshRates = await platform.stopRefreshRateWatch();
    // Memory next: it should reflect the end of the scroll.
    final pssKb = await platform.totalPssKb();
    await Future<void>.delayed(timingsFlushDelay);
    if (!mounted || run != _run) return;
    _stopAwaitingRebuild();
    _stopCollecting();
    final device = await platform.deviceInfo();
    final store = await platform.storeName();
    final coldStart = await platform.coldStart(gitSha);
    if (!mounted || run != _run) return;

    final report = buildReport(
      run: BenchmarkRun(
        delivered: [for (final t in _timings) _sample(t)],
        begun: {..._begun},
        windowStartUs: _windowStartUs,
        windowEndUs: _windowEndUs,
        refreshRates: refreshRates,
      ),
      preparation: Preparation(
        tapToWindowUs: _sinceTap.elapsedMicroseconds,
        rebuiltList: _rebuiltList,
        rebuild: _rebuildTiming == null ? null : _sample(_rebuildTiming!),
      ),
      device: device,
      store: store,
      buildMode: _buildMode,
      commit: gitSha,
      pssKb: pssKb,
      coldStarts: coldStart?.recent ?? const [],
    );
    setState(() => _running = false);
    logReport(report);
    await Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => ReportScreen(report: report)),
    );
  }

  static FrameSample _sample(FrameTiming t) => FrameSample(
    frameNumber: t.frameNumber,
    vsyncStartUs: t.timestampInMicroseconds(FramePhase.vsyncStart),
    buildUs: t.buildDuration.inMicroseconds,
    rasterUs: t.rasterDuration.inMicroseconds,
    totalUs: t.totalSpan.inMicroseconds,
  );

  void _stopCollecting() {
    if (!_collecting) return;
    _collecting = false;
    SchedulerBinding.instance.removeTimingsCallback(_onTimings);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    if (_running) unawaited(widget.platform.stopRefreshRateWatch());
    _stopAwaitingRebuild();
    _stopCollecting();
    _ticker.dispose();
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text(Strings.chatTitle)),
      body: AbsorbPointer(
        absorbing: _running,
        child: KeyedSubtree(
          key: ValueKey(_list),
          child: ListView.builder(
            key: const Key('chat-list'),
            controller: _scroll,
            // Newest message at the bottom, as in a messenger.
            reverse: true,
            itemCount: _messages.length,
            itemBuilder: (context, index) =>
                SampleBubble(message: _messages[_messages.length - 1 - index]),
          ),
        ),
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(8),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_interrupted)
                const Padding(
                  padding: EdgeInsets.only(bottom: 8),
                  child: Text(
                    Strings.benchmarkInterrupted,
                    textAlign: TextAlign.center,
                    style: TextStyle(color: AppColors.amber),
                  ),
                ),
              FilledButton(
                key: const Key('benchmark-button'),
                onPressed: _running ? null : _start,
                child: Text(
                  _running ? Strings.benchmarkRunning : Strings.startBenchmark,
                  textAlign: TextAlign.center,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
