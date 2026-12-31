/// What a provider that sends anything off the phone needs around it: the
/// player's yes each time, and a way to give up while the ad is fetched. Both
/// are sheets in the app; nothing is stored.
library;

import 'dart:async';

import 'package:detective_billing/detective_billing.dart';
import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import '../ui/ad_sheets.dart';

/// A provider whose ad takes a while to come.
abstract interface class FetchingAds implements RewardedAds {
  /// True from [show] until the ad is on screen or the attempt is over.
  ValueListenable<bool> get fetching;

  /// Gives up an ad that is not on screen yet.
  void cancel();

  /// True once known that no further ad can be shown in this process.
  bool get spent;
}

class ConsentAds implements RewardedAds {
  ConsentAds(this.ads);

  final FetchingAds ads;

  /// Of the app that shows the sheets; `GameApp` sets it.
  static GlobalKey<NavigatorState>? navigator;

  /// True while the consent sheet is open: no ad is on its way yet.
  static final asking = ValueNotifier(false);

  bool _busy = false;

  /// Declining is [AdResult.declined], and no ad is asked for.
  @override
  Future<AdResult> show() async {
    final state = navigator?.currentState;
    if (_busy || state == null) return AdResult.unavailable;
    // Nothing to agree to, and nothing of the SDK is asked.
    if (ads.spent) return AdResult.restartNeeded;
    _busy = true;
    try {
      final bool agreed;
      asking.value = true;
      try {
        agreed = await askAdConsent(state);
      } finally {
        asking.value = false;
      }
      if (!agreed) return AdResult.declined;
      final result = ads.show();
      _showFetching(state);
      return await result;
    } finally {
      _busy = false;
    }
  }

  /// Until the ad is on screen or over. Leaving the sheet cancels.
  void _showFetching(NavigatorState state) {
    if (!ads.fetching.value) return;
    final route = adFetchingRoute(state.context);
    var done = false;
    void close() {
      if (done || ads.fetching.value) return;
      done = true;
      ads.fetching.removeListener(close);
      if (route.isActive) state.removeRoute(route);
    }

    unawaited(
      state.push(route).then((_) {
        if (done) return;
        done = true;
        ads.fetching.removeListener(close);
        ads.cancel();
      }),
    );
    ads.fetching.addListener(close);
  }
}
