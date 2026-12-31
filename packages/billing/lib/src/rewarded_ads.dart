import 'dart:async';

/// How showing a rewarded ad ended.
enum AdResult {
  /// Watched to the end. The only result that unlocks anything.
  earned,

  /// Closed early, or given up while it was fetched.
  dismissed,

  /// The player did not agree to the ad; the provider was not asked for one.
  declined,

  /// No ad could be had: offline, no fill, or no provider.
  unavailable,

  /// It started or tried to and broke.
  failed,

  /// Nothing was unlocked, and no further ad can be shown until the app is
  /// closed and started again.
  restartNeeded,
}

/// The port to a provider of rewarded ads.
abstract interface class RewardedAds {
  /// Shows one ad. Completes exactly once and never with an error. While one
  /// call is running, another gives [AdResult.unavailable] and shows nothing.
  Future<AdResult> show();
}

/// A build without a provider.
class NoRewardedAds implements RewardedAds {
  const NoRewardedAds();

  @override
  Future<AdResult> show() async => AdResult.unavailable;
}

/// Turns an ad SDK's callbacks into one [AdResult] per attempt. An adapter
/// keeps one, starts an attempt in each [RewardedAds.show] and reports every
/// callback here, never to an attempt.
///
/// Each report names the placement the SDK's callback is about and the
/// [AdAttempt.token] its listener was made with. Capture that token in the
/// listener; never keep "the current token" in a field. A report that does not
/// match the running attempt in both is ignored, a reward too.
///
/// ```
/// final attempt = attempts.start(placement);
/// if (attempt == null) return AdResult.unavailable;
/// final token = attempt.token;
/// sdk.load(placement, onReward: (p) => attempts.reward(p, token), ...);
/// return attempt.result;
/// ```
///
/// The first deciding report wins: [reward], [closed], [unavailable], [failed]
/// or a timeout. Everything after it is ignored. So an adapter whose SDK
/// reports closing before the reward must hold back [closed] until the reward
/// has had its chance.
class AdAttempts {
  AdAttempts({
    this.loadTimeout = const Duration(seconds: 30),
    this.showTimeout = const Duration(minutes: 5),
  });

  /// From the start until [shown].
  final Duration loadTimeout;

  /// From [shown] until a deciding report.
  final Duration showTimeout;

  AdAttempt? _running;

  /// Null while an earlier attempt is undecided.
  AdAttempt? start(String placement) {
    if (_running case final running? when !running.isDone) return null;
    final attempt = AdAttempt._(placement);
    attempt._timer = Timer(
      loadTimeout,
      () => attempt._end(AdResult.unavailable),
    );
    return _running = attempt;
  }

  /// The ad is on screen. Only the first report of an attempt starts
  /// [showTimeout]; a repeated one does not extend it.
  void shown(String placement, AdToken token) {
    final attempt = _match(placement, token);
    if (attempt == null || attempt._shown) return;
    attempt._shown = true;
    attempt._timer.cancel();
    attempt._timer = Timer(showTimeout, () => attempt._end(AdResult.failed));
  }

  /// Decides at once, so that the unlock is stored while the ad is still up.
  void reward(String placement, AdToken token) =>
      _match(placement, token)?._end(AdResult.earned);
  void closed(String placement, AdToken token) =>
      _match(placement, token)?._end(AdResult.dismissed);
  void unavailable(String placement, AdToken token) =>
      _match(placement, token)?._end(AdResult.unavailable);
  void failed(String placement, AdToken token) =>
      _match(placement, token)?._end(AdResult.failed);

  /// The undecided attempt the report belongs to, if it does.
  AdAttempt? _match(String placement, AdToken token) {
    final running = _running;
    return running != null &&
            !running.isDone &&
            identical(running.token, token) &&
            running.placement == placement
        ? running
        : null;
  }
}

/// Stands for one attempt and no other.
final class AdToken {
  AdToken._();
}

/// One showing of an ad. Only [AdAttempts] makes and decides it.
class AdAttempt {
  AdAttempt._(this.placement);

  final String placement;
  final AdToken token = AdToken._();

  final _result = Completer<AdResult>();
  late Timer _timer;
  bool _shown = false;

  Future<AdResult> get result => _result.future;

  /// An adapter must not show an ad once this is true.
  bool get isDone => _result.isCompleted;

  void _end(AdResult result) {
    if (isDone) return;
    _timer.cancel();
    _result.complete(result);
  }
}
