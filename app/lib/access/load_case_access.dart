/// [CaseAccess] as this build has it.
library;

import 'package:detective_billing/detective_billing.dart';
import 'package:detective_engine/save_files.dart';
import 'package:flutter/services.dart';

import 'ads.dart';
import 'case_access.dart';

const accessAsset = 'packages/bundled_cases/access.json';

/// [saves] is the app's one [SaveFiles] and [caseIds] the bundled cases.
Future<CaseAccess> loadCaseAccess({
  required SaveFiles saves,
  required Iterable<String> caseIds,
  AssetBundle? assets,
  RewardedAds? ads,
}) async => CaseAccess.open(
  rules: await loadAccessRules(assets ?? rootBundle, caseIds),
  unlocks: UnlockFiles(saves),
  ads: ads ?? rewardedAds(),
  caseIds: caseIds,
);

/// Never throws.
Future<AccessRules> loadAccessRules(
  AssetBundle assets,
  Iterable<String> caseIds,
) async {
  try {
    final manifest = await AssetManifest.loadFromAssetBundle(assets);
    if (!manifest.listAssets().contains(accessAsset)) return AccessRules.open;
    return AccessRules.parse(await assets.loadString(accessAsset), caseIds);
  } catch (error) {
    return AccessRules.invalid('$error');
  }
}
