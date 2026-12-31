import 'dart:async';
import 'dart:io';

import 'package:detective_billing/detective_billing.dart';
import 'package:detective_billing/fake_ads.dart';
import 'package:detective_engine/save_files.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/access/ads.dart';
import 'package:game_app/access/case_access.dart';
import 'package:game_app/access/load_case_access.dart';
import 'package:game_app/access/stand_in_ad.dart';

import 'case_bundle_test.dart' show MapAssetBundle;

/// A disk whose writes, or reads, can be made to fail.
class Flaky extends SaveFileSystem {
  bool noWrites = false;
  bool noReads = false;

  @override
  Future<List<int>?> read(String path) => noReads
      ? Future.error(const FileSystemException('no'))
      : super.read(path);

  @override
  Future<void> writeFlushed(String path, List<int> bytes) => noWrites
      ? Future.error(const FileSystemException('full'))
      : super.writeFlushed(path, bytes);
}

class Throwing implements RewardedAds {
  @override
  Future<AdResult> show() => throw StateError('broken adapter');
}

void main() {
  const ids = ['free', 'locked_one', 'locked_two'];
  const rules = AccessRules({'locked_one', 'locked_two'});
  late Directory root;
  late Flaky files;

  setUp(() {
    root = Directory.systemTemp.createTempSync('access');
    files = Flaky();
  });
  tearDown(() => root.deleteSync(recursive: true));

  Future<CaseAccess> open(RewardedAds ads, {AccessRules use = rules}) =>
      CaseAccess.open(
        rules: use,
        unlocks: UnlockFiles(SaveFiles(root.path, files: files)),
        ads: ads,
        caseIds: ids,
      );

  Matcher openCase({bool stored = true}) =>
      isA<CaseOpen>().having((s) => s.stored, 'stored', stored);
  Matcher problem(AccessProblem p) =>
      isA<CaseProblem>().having((s) => s.problem, 'problem', p);

  test('only the listed cases are locked', () async {
    final access = await open(FakeRewardedAds());
    expect(access.stateOf('free'), openCase());
    expect(access.stateOf('locked_one'), isA<CaseLocked>());
    expect(await access.watchAd('free'), WatchResult.notLocked);
    expect(() => access.stateOf('other'), throwsArgumentError);
  });

  test('only a watched ad unlocks, and it stays', () async {
    final ads = FakeRewardedAds(
      script: [
        AdResult.dismissed,
        AdResult.declined,
        AdResult.unavailable,
        AdResult.failed,
      ],
    );
    final access = await open(ads);
    for (final result in [
      WatchResult.dismissed,
      WatchResult.declined,
      WatchResult.unavailable,
      WatchResult.failed,
    ]) {
      expect(await access.watchAd('locked_one'), result);
      expect(access.stateOf('locked_one'), isA<CaseLocked>());
    }
    expect(await access.watchAd('locked_one'), WatchResult.unlocked);
    expect(access.stateOf('locked_one'), openCase());
    expect(await access.watchAd('locked_one'), WatchResult.notLocked);
    expect(ads.shows, 5);

    final again = await open(FakeRewardedAds());
    expect(again.stateOf('locked_one'), openCase());
    expect(again.stateOf('locked_two'), isA<CaseLocked>());
  });

  test('a double tap shows one ad, another case is busy', () async {
    final gate = Completer<void>();
    final ads = FakeRewardedAds(wait: () => gate.future);
    final access = await open(ads);
    var changes = 0;
    access.addListener(() => changes++);
    final first = access.watchAd('locked_one');
    final second = access.watchAd('locked_one');
    expect(access.stateOf('locked_one'), isA<CaseShowingAd>());
    expect(await access.watchAd('locked_two'), WatchResult.busy);

    // The app is killed here: nothing was stored.
    final relaunched = await open(FakeRewardedAds());
    expect(relaunched.stateOf('locked_one'), isA<CaseLocked>());

    gate.complete();
    expect(await first, WatchResult.unlocked);
    expect(await second, WatchResult.unlocked);
    expect(ads.shows, 1);
    expect(changes, 2);
  });

  test('a provider that throws has failed', () async {
    final access = await open(Throwing());
    expect(await access.watchAd('locked_one'), WatchResult.failed);
    expect(access.stateOf('locked_one'), isA<CaseLocked>());
  });

  test('a failed write keeps the case open and is retried', () async {
    final ads = FakeRewardedAds();
    final access = await open(ads);
    files.noWrites = true;
    expect(await access.watchAd('locked_one'), WatchResult.unlocked);
    expect(access.stateOf('locked_one'), openCase(stored: false));
    await access.refresh();
    expect(await access.watchAd('locked_one'), WatchResult.notLocked);
    expect(ads.shows, 1);
    files.noWrites = false;
    await access.refresh();
    expect(access.stateOf('locked_one'), openCase());
    final again = await open(FakeRewardedAds());
    expect(again.stateOf('locked_one'), openCase());
  });

  test('a case with a save is open, even a damaged one', () async {
    File('${root.path}/locked_one/save.backup.json')
      ..createSync(recursive: true)
      ..writeAsStringSync('junk');
    File('${root.path}/unlocks.json').writeAsStringSync('junk');
    final access = await open(FakeRewardedAds());
    expect(access.stateOf('locked_one'), openCase());
    expect(access.stateOf('locked_two'), isA<CaseLocked>());
  });

  test('unreadable or newer unlocks are a problem, not an ad', () async {
    final ads = FakeRewardedAds();
    files.noReads = true;
    File('${root.path}/unlocks.json').writeAsStringSync('x');
    final access = await open(ads);
    expect(access.stateOf('free'), openCase());
    expect(access.stateOf('locked_one'), problem(AccessProblem.unreadable));
    expect(await access.watchAd('locked_one'), WatchResult.notLocked);
    files.noReads = false;
    await access.refresh();
    expect(access.stateOf('locked_one'), isA<CaseLocked>());
    expect(ads.shows, 0);
  });

  test('a bad access file opens only what was opened or played', () async {
    File('${root.path}/free/save.json')
      ..createSync(recursive: true)
      ..writeAsStringSync('junk');
    final access = await open(
      FakeRewardedAds(),
      use: const AccessRules.invalid('bad'),
    );
    expect(access.stateOf('free'), openCase());
    expect(access.stateOf('locked_one'), problem(AccessProblem.badRules));
  });

  group('the build', () {
    TestWidgetsFlutterBinding.ensureInitialized();

    test('locks nothing without a file, and reports a bad one', () async {
      final none = await loadAccessRules(MapAssetBundle({}), ids);
      expect(none.locked, isEmpty);
      expect(none.error, isNull);
      final bad = await loadAccessRules(
        MapAssetBundle({accessAsset: '{'}),
        ids,
      );
      expect(bad.error, isNotNull);
    });

    test('the public access file locks nothing', () async {
      final rules = await loadAccessRules(rootBundle, ids);
      expect(rules.locked, isEmpty);
      expect(rules.error, isNull);
      expect(
        (await AssetManifest.loadFromAssetBundle(rootBundle)).listAssets(),
        contains(accessAsset),
      );
    });

    test('has the stand-in in the mock flavor only', () {
      expect(rewardedAds(mock: true), isA<StandInAds>());
      expect(rewardedAds(mock: false), isA<NoRewardedAds>());
      expect(realAdFlavors, {'bazaar', 'myket'});
    });
  });
}
