/// The mock provider. For tests and the mock flavor only, so it is not part of
/// `detective_billing.dart`.
library;

import 'detective_billing.dart';

class FakeRewardedAds implements RewardedAds {
  /// Gives the outcomes of [script] in order, then [then]. [wait] holds each
  /// ad "on screen".
  FakeRewardedAds({
    Iterable<AdResult> script = const [],
    this.then = AdResult.earned,
    this.wait,
  }) : _script = [...script];

  final List<AdResult> _script;
  final AdResult then;
  final Future<void> Function()? wait;

  /// Ads shown.
  int shows = 0;
  bool _busy = false;

  @override
  Future<AdResult> show() async {
    if (_busy) return AdResult.unavailable;
    _busy = true;
    try {
      shows++;
      final result = _script.isEmpty ? then : _script.removeAt(0);
      await wait?.call();
      return result;
    } finally {
      _busy = false;
    }
  }
}
