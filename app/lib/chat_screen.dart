import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/scheduler.dart';
import 'package:material_ui/material_ui.dart';

import 'benchmark_stats.dart';
import 'message_bubble.dart';
import 'platform_info.dart';
import 'report.dart';
import 'report_screen.dart';
import 'sample_messages.dart';
import 'strings.dart';

const benchmarkDuration = Duration(seconds: 30);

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
    with SingleTickerProviderStateMixin {
  final _messages = generateMessages();
  final _scroll = ScrollController();
  late final Ticker _ticker = createTicker(_onTick);
  final _timings = <FrameTiming>[];
  bool _running = false;
  bool _collecting = false;
  Duration _lastTick = Duration.zero;
  double _direction = 1;
  int _firstFrame = 0;

  void _start() {
    setState(() => _running = true);
    _scroll.jumpTo(0);
    _timings.clear();
    _direction = 1;
    _lastTick = Duration.zero;
    _firstFrame = PlatformDispatcher.instance.frameData.frameNumber;
    _collecting = true;
    SchedulerBinding.instance.addTimingsCallback(_onTimings);
    _ticker.start();
  }

  void _onTimings(List<FrameTiming> timings) => _timings.addAll(timings);

  void _onTick(Duration elapsed) {
    if (elapsed >= benchmarkDuration) {
      _finish();
      return;
    }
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
    final lastFrame = PlatformDispatcher.instance.frameData.frameNumber;
    final platform = widget.platform;
    // Memory first: it should reflect the end of the scroll.
    final pssKb = await platform.totalPssKb();
    await Future<void>.delayed(timingsFlushDelay);
    if (!mounted) return;
    _stopCollecting();
    final device = await platform.deviceInfo();
    final store = await platform.storeName();
    final coldStartMs = await platform.coldStartMs();
    if (!mounted) return;

    // Keep only frames drawn during the scroll.
    final frames = [
      for (final t in _timings)
        if (t.frameNumber < 0 ||
            (t.frameNumber > _firstFrame && t.frameNumber <= lastFrame))
          FrameSample(
            buildUs: t.buildDuration.inMicroseconds,
            rasterUs: t.rasterDuration.inMicroseconds,
            totalUs: t.totalSpan.inMicroseconds,
          ),
    ];
    final report = buildReport(
      frames: frames,
      device: device,
      store: store,
      buildMode: _buildMode,
      pssKb: pssKb,
      coldStartMs: coldStartMs,
    );
    setState(() => _running = false);
    await Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => ReportScreen(report: report)),
    );
  }

  void _stopCollecting() {
    if (!_collecting) return;
    _collecting = false;
    SchedulerBinding.instance.removeTimingsCallback(_onTimings);
  }

  @override
  void dispose() {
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
        child: ListView.builder(
          key: const Key('chat-list'),
          controller: _scroll,
          // Newest message at the bottom, as in a messenger.
          reverse: true,
          itemCount: _messages.length,
          itemBuilder: (context, index) =>
              MessageBubble(message: _messages[_messages.length - 1 - index]),
        ),
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(8),
          child: FilledButton(
            key: const Key('benchmark-button'),
            onPressed: _running ? null : _start,
            child: Text(
              _running ? Strings.benchmarkRunning : Strings.startBenchmark,
              textAlign: TextAlign.center,
            ),
          ),
        ),
      ),
    );
  }
}
