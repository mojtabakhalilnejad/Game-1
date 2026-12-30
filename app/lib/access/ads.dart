/// Which provider of rewarded ads a build has (ADR 0004).
library;

import 'package:detective_billing/detective_billing.dart';
import 'package:detective_billing/fake_ads.dart';

import '../main.dart' show isMockBuild;

/// The store flavors with a real provider. `tool/check_access.py` reads this
/// line: a build of any other store flavor may not lock a case. Add a flavor
/// only together with its provider in [rewardedAds].
const Set<String> realAdFlavors = {};

/// The fake is for the mock flavor only. It "shows" nothing for two seconds
/// and then counts as watched.
RewardedAds rewardedAds({bool mock = isMockBuild}) => mock
    ? FakeRewardedAds(
        wait: () => Future<void>.delayed(const Duration(seconds: 2)),
      )
    : const NoRewardedAds();
