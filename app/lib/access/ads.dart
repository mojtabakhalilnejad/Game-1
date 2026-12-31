/// Which provider of rewarded ads a build has (ADR 0004).
library;

import 'package:detective_billing/detective_billing.dart';

import '../main.dart' show isAdTestBuild, isMockBuild;
import 'adivery_ads.dart';
import 'consent_ads.dart';
import 'stand_in_ad.dart';

/// The store flavors with a real provider. `tool/check_access.py` reads this
/// line: a build of any other store flavor may not lock a case. Add a flavor
/// only together with its provider in [rewardedAds].
const Set<String> realAdFlavors = {};

/// The stand-in is for the mock flavor only. `tool/check_access.py` reads this
/// declaration too.
RewardedAds rewardedAds({bool mock = isMockBuild}) =>
    mock ? const StandInAds() : unmockedAds();

/// The test flavor's provider; one for the app.
final RewardedAds adTestAds = ConsentAds(AdiveryAds());

/// Of the flavors without the stand-in, only `adtest` has a provider.
RewardedAds unmockedAds({bool adTest = isAdTestBuild}) =>
    adTest ? adTestAds : const NoRewardedAds();
