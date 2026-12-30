import 'dart:async';

/// How showing a rewarded ad ended.
enum AdResult {
  /// Watched to the end. The only result that unlocks anything.
  earned,

  /// Closed early.
  dismissed,

  /// No ad could be had: offline, no fill, or no provider.
  unavailable,

  /// It started or tried to and broke.
  failed,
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

/// Turns an ad SDK's callbacks into one [result], for adapters. Make one per
/// [RewardedAds.show].
///
/// The first deciding call wins: [reward], [closed], [unavailable], [failed]
/// or a timeout. Everything after it is ignored, also a late reward. So an
/// adapter whose SDK reports closing before the reward must hold back
/// [closed] until the reward has had its chance.
class AdAttempt {
  AdAttempt({
    this.loadTimeout = const Duration(seconds: 30),
    this.showTimeout = const Duration(minutes: 5),
  }) {
    _timer = Timer(loadTimeout, unavailable);
  }

  /// From the start until [shown].
  final Duration loadTimeout;

  /// From [shown] until a deciding call.
  final Duration showTimeout;

  final _result = Completer<AdResult>();
  late Timer _timer;

  Future<AdResult> get result => _result.future;

  /// An adapter must not show an ad once this is true.
  bool get isDone => _result.isCompleted;

  /// The ad is on screen.
  void shown() {
    if (isDone) return;
    _timer.cancel();
    _timer = Timer(showTimeout, failed);
  }

  /// Decides at once, so that the unlock is stored while the ad is still up.
  void reward() => _end(AdResult.earned);
  void closed() => _end(AdResult.dismissed);
  void unavailable() => _end(AdResult.unavailable);
  void failed() => _end(AdResult.failed);

  void _end(AdResult result) {
    if (isDone) return;
    _timer.cancel();
    _result.complete(result);
  }
}
