/// Adivery's rewarded ad, over a channel to the native side. Only the test
/// flavor uses it so far. Ask for consent before [AdiveryAds.show]: see
/// `ConsentAds`.
library;

import 'dart:async';

import 'package:detective_billing/detective_billing.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

import 'consent_ads.dart';

const adsChannel = 'ir.gameone.game_app/ads';

/// One per app, as it keeps the one [AdAttempts].
///
/// To native: `load`, `show`, `cancel`. From native: `loaded`, `shown`,
/// `closed` and `error`. Each carries the number of its attempt. Only a
/// `closed` with `rewarded: true`, for the running attempt, after its `shown`,
/// is [AdResult.earned]. Nothing reaches the native side outside [show].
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
  _Run? _run;

  /// From the start of an attempt until its ad is on screen or it is over.
  @override
  ValueListenable<bool> get fetching => _fetching;

  @override
  Future<AdResult> show() async {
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
    // An ad that loads from now on must not appear.
    if (!run.closed) unawaited(_ask('cancel', run.number));
    if (identical(_run, run)) {
      _run = null;
      _fetching.value = false;
    }
    return result;
  }

  /// Gives up an ad that is not on screen yet: [AdResult.dismissed].
  @override
  void cancel() {
    final run = _run;
    if (run == null || run.shown) return;
    _attempts.closed(_placement, run.attempt.token);
  }

  Future<void> _load(_Run run) async {
    if (!await _ask('load', run.number)) _broke(run);
  }

  /// False for anything but a plain yes, also without a native side.
  Future<bool> _ask(String method, int number) async {
    try {
      return await channel.invokeMethod<Object?>(method, {'attempt': number}) ==
          true;
    } catch (_) {
      return false;
    }
  }

  Future<Object?> _onCall(MethodCall call) async {
    final run = _run;
    final arguments = call.arguments;
    if (run == null ||
        run.attempt.isDone ||
        arguments is! Map ||
        arguments['attempt'] != run.number ||
        arguments['attempt'] is! int) {
      return null;
    }
    final token = run.attempt.token;
    switch (call.method) {
      case 'loaded':
        if (run.asked) return null;
        run.asked = true;
        unawaited(
          _ask('show', run.number).then((started) {
            if (!started) _broke(run);
          }),
        );
      case 'shown':
        // An ad nobody asked to show is not this attempt's.
        if (!run.asked) return null;
        run.shown = true;
        _attempts.shown(_placement, token);
        _fetching.value = false;
      case 'closed':
        run.closed = true;
        if (!run.shown) {
          _attempts.unavailable(_placement, token);
        } else if (arguments['rewarded'] == true) {
          _attempts.reward(_placement, token);
        } else {
          _attempts.closed(_placement, token);
        }
      case 'error':
        _broke(run);
    }
    return null;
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

  /// The native side said the ad is closed.
  bool closed = false;
}
