/// Adivery's rewarded ad, over a channel to the native side, for the flavors
/// with the SDK (`ads.dart`). Ask for consent before [AdiveryAds.show]: see
/// `ConsentAds`.
library;

import 'dart:async';

import 'package:detective_billing/detective_billing.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

import 'consent_ads.dart';

const adsChannel = 'ir.gameone.game_app/ads';

/// The answer of `load` once an ad was asked to show in this process.
const adsSpent = 'spent';

/// One per app, as it keeps the one [AdAttempts].
///
/// To native: `load`, `show`, `cancel`. From native: `loaded`, `shown`,
/// `closed` and `error`. Each carries the number of its attempt. Only a
/// `closed` with `rewarded: true`, for the running attempt, after its `shown`,
/// can be [AdResult.earned]. Nothing reaches the native side outside [show].
///
/// The SDK's `rewarded` alone is not enough: its web page decides it, also for a
/// video that did not play. `closed` says what the native side saw: `unchecked`
/// (it could not tell), `players` (videos in the ad) and `completed` (those that
/// completed without an error). Every video must have completed. An ad with no
/// video is as the SDK says.
///
/// The number is not proof of whose ad an event is about: the SDK hands every
/// event of the placement to the newest listener. So a process shows one ad at
/// most. Native code holds that, over a rebuilt engine, and answers `load` with
/// `spent`. Once `show` was sent this adapter asks for nothing more, unless the
/// native side answers `false`: it did not start the ad. From then on every try
/// that does not earn is [AdResult.restartNeeded].
class AdiveryAds implements FetchingAds {
  AdiveryAds({
    AdAttempts? attempts,
    this.channel = const MethodChannel(adsChannel),
  }) : _attempts = attempts ?? AdAttempts();

  final MethodChannel channel;
  final AdAttempts _attempts;

  /// The one placement; which unit it is, the native side knows.
  static const _placement = 'rewarded';

  final _fetching = ValueNotifier(false);
  int _number = 0;

  /// The latest attempt, kept after it ended: its ad may still be open.
  _Run? _run;

  bool _spent = false;

  @override
  bool get spent => _spent;

  /// From the start of an attempt until its ad is on screen or it is over.
  @override
  ValueListenable<bool> get fetching => _fetching;

  @override
  Future<AdResult> show() async {
    if (_spent) return AdResult.restartNeeded;
    final attempt = _attempts.start(_placement);
    if (attempt == null) return AdResult.unavailable;
    final run = _run = _Run(++_number, attempt);
    _fetching.value = true;
    try {
      channel.setMethodCallHandler(_onCall);
      unawaited(_load(run));
    } catch (_) {
      _broke(run);
    }
    final result = await attempt.result;
    // An ad that loads from now on must not appear. Once `show` was sent, the
    // native side must keep listening: `closed` is what ends the wait.
    if (!run.asked || run.refused) unawaited(_ask('cancel', run.number));
    if (identical(_run, run)) _fetching.value = false;
    return _spent && result != AdResult.earned
        ? AdResult.restartNeeded
        : result;
  }

  /// Gives up an ad that is not on screen yet: [AdResult.dismissed].
  @override
  void cancel() {
    final run = _run;
    if (run == null || run.shown) return;
    _attempts.closed(_placement, run.attempt.token);
  }

  Future<void> _load(_Run run) async {
    final answer = await _ask('load', run.number);
    if (answer == adsSpent) _spent = true;
    if (answer != true) _broke(run);
  }

  /// The native side's answer; null if there is none.
  Future<Object?> _ask(String method, int number) async {
    try {
      return await channel.invokeMethod<Object?>(method, {'attempt': number});
    } catch (_) {
      return null;
    }
  }

  Future<Object?> _onCall(MethodCall call) async {
    final run = _run;
    final arguments = call.arguments;
    if (run == null ||
        arguments is! Map ||
        arguments['attempt'] != run.number ||
        arguments['attempt'] is! int) {
      return null;
    }
    final token = run.attempt.token;
    // AdAttempts ignores what reaches a finished token.
    switch (call.method) {
      case 'loaded':
        if (run.asked || run.attempt.isDone) return null;
        run.asked = true;
        _spent = true;
        unawaited(
          _ask('show', run.number).then((started) {
            if (started != false) return;
            // With a `shown`, an ad is on screen whatever the answer was.
            if (!run.shown) {
              run.refused = true;
              _spent = false;
            }
            _broke(run);
          }),
        );
      case 'shown':
        // An ad nobody asked to show is not this attempt's.
        if (!run.asked) return null;
        run.shown = true;
        _attempts.shown(_placement, token);
        if (!run.attempt.isDone) _fetching.value = false;
      case 'closed':
        // Without its `shown` it is another ad's.
        if (!run.shown) return null;
        if (arguments['rewarded'] == true && _watched(arguments)) {
          _attempts.reward(_placement, token);
        } else {
          _attempts.closed(_placement, token);
        }
      case 'error':
        if (!run.asked) _broke(run);
    }
    return null;
  }

  /// Anything missing or of another type is not watched.
  static bool _watched(Map<Object?, Object?> closed) {
    final players = closed['players'];
    final completed = closed['completed'];
    return closed['unchecked'] == false &&
        players is int &&
        completed is int &&
        players >= 0 &&
        completed == players;
  }

  void _broke(_Run run) => run.shown
      ? _attempts.failed(_placement, run.attempt.token)
      : _attempts.unavailable(_placement, run.attempt.token);
}

class _Run {
  _Run(this.number, this.attempt);

  /// Names the attempt on the channel; its token is what guards it.
  final int number;
  final AdAttempt attempt;

  /// `show` was sent.
  bool asked = false;
  bool shown = false;

  /// The native side did not start the ad.
  bool refused = false;
}
