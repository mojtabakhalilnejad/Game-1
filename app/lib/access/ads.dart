/// Which provider of rewarded ads a build has (ADR 0004).
library;

import 'package:detective_billing/detective_billing.dart';
import 'package:flutter/services.dart' show appFlavor;

import '../main.dart' show isAdTestBuild, isMockBuild;
import 'adivery_ads.dart';
import 'consent_ads.dart';
import 'stand_in_ad.dart';

/// The store flavors with a real provider. `tool/check_access.py` reads this
/// line: a build of any other store flavor may not lock a case. Add a flavor
/// only together with its provider in [rewardedAds].
const Set<String> realAdFlavors = {'bazaar', 'myket'};

/// The stand-in is for the mock flavor only. `tool/check_access.py` reads this
/// declaration too.
RewardedAds rewardedAds({bool mock = isMockBuild}) =>
    mock ? const StandInAds() : unmockedAds();

/// The provider of the flavors with the ad SDK; one for the app. Nothing of the
/// SDK runs before its first [RewardedAds.show], so not without a locked case.
final RewardedAds sdkAds = ConsentAds(AdiveryAds());

/// Of the flavors without the stand-in, [realAdFlavors] and `adtest` have a
/// provider.
RewardedAds unmockedAds({
  bool adTest = isAdTestBuild,
  String? flavor = appFlavor,
}) => adTest || realAdFlavors.contains(flavor) ? sdkAds : const NoRewardedAds();
