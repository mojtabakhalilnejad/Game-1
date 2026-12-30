/// Which provider of rewarded ads a build has (ADR 0004).
library;

import 'package:detective_billing/detective_billing.dart';

import '../main.dart' show isMockBuild;
import 'stand_in_ad.dart';

/// The store flavors with a real provider. `tool/check_access.py` reads this
/// line: a build of any other store flavor may not lock a case. Add a flavor
/// only together with its provider in [rewardedAds].
const Set<String> realAdFlavors = {};

/// The stand-in is for the mock flavor only. `tool/check_access.py` reads this
/// declaration too.
RewardedAds rewardedAds({bool mock = isMockBuild}) =>
    mock ? const StandInAds() : const NoRewardedAds();
