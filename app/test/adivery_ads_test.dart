/// The adapter against a fake native side.
library;

import 'dart:async';
import 'dart:io';

import 'package:detective_billing/detective_billing.dart';
import 'package:detective_engine/save_files.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/access/adivery_ads.dart';
import 'package:game_app/access/ads.dart';
import 'package:game_app/access/case_access.dart';

import 'ad_support.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late FakeNative native;
  late AdiveryAds ads;

  setUp(() {
    native = FakeNative();
    ads = AdiveryAds();
  });
  tearDown(() => native.remove());

  /// Runs one attempt with [script] sending the native events.
  Future<AdResult> run(Future<void> Function() script) async {
    final result = ads.show();
    await pump();
    await script();
    return result;
  }

  Future<void> upToShown() async {
    await native.send('loaded');
    await native.send('shown');
  }

  test('nothing reaches the native side before show', () {
    AdiveryAds();
    unmockedAds(adTest: true);
    expect(native.calls, isEmpty);
    expect(unmockedAds(adTest: false), isA<NoRewardedAds>());
    expect(unmockedAds(), isA<NoRewardedAds>());
  });

  test('bazaar, myket and adtest have the SDK, and nothing else does', () {
    expect(realAdFlavors, {'bazaar', 'myket'});
    for (final flavor in realAdFlavors) {
      expect(unmockedAds(adTest: false, flavor: flavor), same(sdkAds));
    }
    expect(unmockedAds(adTest: true), same(sdkAds));
    for (final flavor in ['mock', 'other', null]) {
      expect(unmockedAds(adTest: false, flavor: flavor), isA<NoRewardedAds>());
    }
    expect(native.calls, isEmpty);
  });

  test('loaded, shown, closed with a reward: earned', () async {
    final result = await run(() async {
      expect(ads.fetching.value, isTrue);
      await upToShown();
      expect(ads.fetching.value, isFalse);
      await native.send('closed', {'rewarded': true});
    });
    expect(result, AdResult.earned);
    await pump();
    expect(native.calls, ['load 1', 'show 1']);
  });

  for (final (name, extra) in [
    ('false', {'rewarded': false}),
    ('missing', <String, Object?>{}),
    ('a number', {'rewarded': 1}),
    ('a text', {'rewarded': 'true'}),
    ('null', {'rewarded': null}),
  ]) {
    test('rewarded $name is not earned', () async {
      final result = await run(() async {
        await upToShown();
        await native.send('closed', extra);
      });
      expect(result, AdResult.dismissed);
    });
  }

  for (final (name, players, completed) in [
    ('with no video', 0, 0),
    ('whose video completed', 1, 1),
    ('whose two videos completed', 2, 2),
  ]) {
    test('a rewarded ad $name: earned', () async {
      final result = await run(() async {
        await upToShown();
        await native.send('closed', {
          'rewarded': true,
          'players': players,
          'completed': completed,
        });
      });
      expect(result, AdResult.earned);
    });
  }

  for (final (name, seen) in <(String, Map<String, Object?>)>[
    ('whose video did not complete', {'players': 1, 'completed': 0}),
    ('one of whose videos did not', {'players': 2, 'completed': 1}),
    ('with more completed than videos', {'players': 0, 'completed': 1}),
    ('with a negative count', {'players': -1, 'completed': -1}),
    ('that could not be checked', {'unchecked': true}),
    ('not said to be checked', {'unchecked': null}),
    ('with no count of videos', {'players': null, 'completed': null}),
    ('with no count of completed', {'completed': null}),
    ('with counts as text', {'players': '1', 'completed': '1'}),
  ]) {
    test('the SDK rewards an ad $name: not earned', () async {
      final result = await run(() async {
        await upToShown();
        await native.send('closed', {'rewarded': true, ...seen});
      });
      expect(result, AdResult.dismissed);
    });
  }

  test('a closed that says nothing of the video is not earned', () async {
    final result = await run(() async {
      await upToShown();
      await native.raw('closed', {'attempt': 1, 'rewarded': true});
    });
    expect(result, AdResult.dismissed);
  });

  test('watched but not rewarded by the SDK is not earned', () async {
    final result = await run(() async {
      await upToShown();
      await native.send('closed', {
        'rewarded': false,
        'players': 1,
        'completed': 1,
      });
    });
    expect(result, AdResult.dismissed);
  });

  for (final (name, events) in [
    ('at once', <String>[]),
    ('after loaded', ['loaded']),
    ('after a shown nobody asked for', ['shown']),
  ]) {
    testWidgets('closed with a reward before shown is nothing, $name', (
      tester,
    ) async {
      AdResult? result;
      unawaited(ads.show().then((r) => result = r));
      await tester.pump();
      for (final event in events) {
        unawaited(native.send(event));
        await tester.pump();
      }
      unawaited(native.send('closed', {'rewarded': true}));
      await tester.pump();
      expect(result, isNull);
      await tester.pump(const Duration(seconds: 30));
      expect(result, AdResult.unavailable);
    });
  }

  test('an error before show was asked is unavailable', () async {
    expect(
      await run(() => native.send('error', {'reason': 'offline'})),
      AdResult.unavailable,
    );
    await pump();
    expect(native.calls, ['load 1', 'cancel 1']);
  });

  test('an error after show was asked may be an older load\'s', () async {
    for (final before in [
      ['loaded'],
      ['loaded', 'shown'],
    ]) {
      final result = await run(() async {
        for (final event in before) {
          await native.send(event);
        }
        await native.send('error', {'reason': 'late'});
        await native.send('shown');
        await native.send('closed', {'rewarded': true});
      });
      expect(result, AdResult.earned, reason: '$before');
    }
  });

  for (final (name, before) in [
    ('before its shown', ['loaded']),
    ('after its shown', ['loaded', 'shown']),
  ]) {
    testWidgets('no new attempt while an asked ad is open, given up $name', (
      tester,
    ) async {
      AdResult? first;
      unawaited(ads.show().then((r) => first = r));
      await tester.pump();
      for (final event in before) {
        unawaited(native.send(event));
        await tester.pump();
      }
      ads.cancel();
      await tester.pump(const Duration(minutes: 6));
      expect(first, isNotNull);

      // The player asks again. Had the native side been asked to load, its
      // new listener would hear the old ad: `send` tags events with the number
      // of the latest load, which is what that listener would do.
      AdResult? second;
      unawaited(ads.show().then((r) => second = r));
      await tester.pump();
      for (final event in ['loaded', 'shown']) {
        unawaited(native.send(event));
        await tester.pump();
      }
      unawaited(native.send('closed', {'rewarded': true}));
      await tester.pump();
      expect(second, AdResult.unavailable);
      expect(native.calls, ['load 1', 'show 1']);
    });
  }

  test('the old ad closing frees the next attempt', () async {
    await run(() async {
      await native.send('loaded');
      ads.cancel();
    });
    // An error and a closed with no shown before it prove nothing.
    await native.send('error');
    await native.send('closed', {'rewarded': true});
    expect(await ads.show(), AdResult.unavailable);
    await native.send('shown');
    expect(await ads.show(), AdResult.unavailable);
    await native.send('closed', {'rewarded': true});
    final result = await run(() async {
      await upToShown();
      await native.send('closed', {'rewarded': true});
    });
    expect(result, AdResult.earned);
    expect(native.calls, ['load 1', 'show 1', 'load 2', 'show 2']);
  });

  testWidgets('old events through the listener of the next attempt', (
    tester,
  ) async {
    // The first load never answered, so nothing was asked to show.
    unawaited(ads.show());
    await tester.pump(const Duration(seconds: 30));
    AdResult? result;
    unawaited(ads.show().then((r) => result = r));
    await tester.pump();
    // What the old load or an old ad could still say, tagged as the new one.
    unawaited(native.send('closed', {'rewarded': true}));
    unawaited(native.send('loaded'));
    await tester.pump();
    unawaited(native.send('error', {'reason': 'the old load'}));
    unawaited(native.send('closed', {'rewarded': true}));
    await tester.pump();
    expect(result, isNull);
    unawaited(native.send('shown'));
    unawaited(native.send('closed', {'rewarded': false}));
    await tester.pump();
    expect(result, AdResult.dismissed);
    expect(native.calls, ['load 1', 'cancel 1', 'load 2', 'show 2']);
  });

  test('a show answered false frees the next attempt', () async {
    native.answers['show'] = () async => false;
    expect(await run(() => native.send('loaded')), AdResult.unavailable);
    await pump();
    native.answers.remove('show');
    final result = await run(() async {
      await upToShown();
      await native.send('closed', {'rewarded': true});
    });
    expect(result, AdResult.earned);
    expect(native.calls, ['load 1', 'show 1', 'cancel 1', 'load 2', 'show 2']);
  });

  for (final (name, answer) in <(String, Future<Object?> Function())>[
    ('null', () async => null),
    ('not a bool', () async => 'no'),
    // The ad was started, and then the answer was lost.
    ('an exception', () async => throw PlatformException(code: 'x')),
  ]) {
    testWidgets('a show answered $name: the ad may have started', (
      tester,
    ) async {
      native.answers['show'] = answer;
      AdResult? first;
      unawaited(ads.show().then((r) => first = r));
      await tester.pump();
      unawaited(native.send('loaded'));
      await tester.pump();
      expect(first, isNull);
      await tester.pump(const Duration(seconds: 30));
      expect(first, AdResult.unavailable);
      expect(await ads.show(), AdResult.unavailable);
      expect(native.calls, ['load 1', 'show 1']);

      // Its close, after its screen, ends it.
      unawaited(native.send('shown'));
      unawaited(native.send('closed', {'rewarded': true}));
      await tester.pump();
      unawaited(ads.show());
      await tester.pump();
      expect(native.calls.last, 'load 2');
      await tester.pump(const Duration(seconds: 30));
    });
  }

  testWidgets('a show with no answer yet, then shown and closed: earned', (
    tester,
  ) async {
    native.answers['show'] = () async => throw PlatformException(code: 'x');
    AdResult? result;
    unawaited(ads.show().then((r) => result = r));
    await tester.pump();
    for (final event in ['loaded', 'shown']) {
      unawaited(native.send(event));
      await tester.pump();
    }
    unawaited(native.send('closed', {'rewarded': true}));
    await tester.pump();
    expect(result, AdResult.earned);
  });

  test('another, a past or a malformed attempt is ignored', () async {
    await run(() async {
      await upToShown();
      await native.send('closed', {'rewarded': false});
    });
    final result = ads.show();
    await pump();
    await upToShown();
    for (final arguments in <Object?>[
      {'attempt': 1, 'rewarded': true},
      {'attempt': 3, 'rewarded': true},
      {'attempt': '2', 'rewarded': true},
      {'attempt': 2.0, 'rewarded': true},
      {'rewarded': true},
      [2, true],
      'closed',
      null,
    ]) {
      await native.raw('closed', arguments);
      await native.raw('error', arguments is Map ? arguments : null);
    }
    await native.send('unknown', {'rewarded': true});
    var done = false;
    unawaited(result.then((_) => done = true));
    await pump();
    expect(done, isFalse);
    await native.send('closed', {'rewarded': true});
    expect(await result, AdResult.earned);
  });

  test('events without an attempt are harmless', () async {
    await run(() => native.send('error'));
    await native.raw('closed', {'attempt': 1, 'rewarded': true});
    expect(await run(() => native.send('error')), AdResult.unavailable);
  });

  test('one attempt at a time; loaded twice shows once', () async {
    final first = ads.show();
    expect(await ads.show(), AdResult.unavailable);
    await pump();
    await native.send('loaded');
    await native.send('loaded');
    await native.send('shown');
    await native.send('closed', {'rewarded': true});
    expect(await first, AdResult.earned);
    expect(native.calls, ['load 1', 'show 1']);
  });

  for (final method in ['load']) {
    for (final (name, answer) in <(String, Future<Object?> Function())>[
      ('false', () async => false),
      ('null', () async => null),
      ('not a bool', () async => 'yes'),
      ('an exception', () async => throw PlatformException(code: 'x')),
    ]) {
      test('$method answers $name: unavailable', () async {
        native.answers[method] = answer;
        final result = await run(() => native.send('loaded'));
        expect(result, AdResult.unavailable);
        // At once: nothing that loads afterwards is shown.
        await pump();
        expect(native.calls, ['load 1', 'cancel 1']);
      });
    }
  }

  test('show answers false: unavailable', () async {
    native.answers['show'] = () async => false;
    expect(await run(() => native.send('loaded')), AdResult.unavailable);
  });

  test('no native side at all: unavailable', () async {
    native.remove();
    expect(await ads.show(), AdResult.unavailable);
  });

  test('show fails after shown: failed', () async {
    final answer = Completer<bool>();
    native.answers['show'] = () => answer.future;
    final result = await run(() async {
      await upToShown();
      answer.complete(false);
    });
    expect(result, AdResult.failed);
    // The ad is on screen: the answer frees nothing.
    expect(await ads.show(), AdResult.unavailable);
    expect(native.calls, ['load 1', 'show 1']);
  });

  test('cancel while fetching: dismissed, and never shown', () async {
    final result = await run(() async {
      ads.cancel();
      await native.send('loaded');
    });
    expect(result, AdResult.dismissed);
    await native.send('loaded');
    await pump();
    expect(native.calls, ['load 1', 'cancel 1']);
  });

  test('cancel after show was asked but before shown', () async {
    final result = await run(() async {
      await native.send('loaded');
      ads.cancel();
      await native.send('shown');
      await native.send('closed', {'rewarded': true});
    });
    expect(result, AdResult.dismissed);
    await pump();
    // No cancel: the native side has to hear the ad close.
    expect(native.calls, ['load 1', 'show 1']);
  });

  test('cancel does nothing to an ad on screen, or without one', () async {
    ads.cancel();
    final result = await run(() async {
      await upToShown();
      ads.cancel();
      await native.send('closed', {'rewarded': true});
    });
    expect(result, AdResult.earned);
  });

  testWidgets('a load that hangs or answers late times out, never shown', (
    tester,
  ) async {
    final gate = Completer<bool>();
    native.answers['load'] = () => gate.future;
    AdResult? result;
    unawaited(ads.show().then((r) => result = r));
    await tester.pump(const Duration(seconds: 29));
    expect(result, isNull);
    await tester.pump(const Duration(seconds: 1));
    expect(result, AdResult.unavailable);
    expect(ads.fetching.value, isFalse);
    gate.complete(true);
    unawaited(native.send('loaded'));
    await tester.pump();
    expect(native.calls, ['load 1', 'cancel 1']);
  });

  testWidgets('on screen too long: failed, and a late reward is nothing', (
    tester,
  ) async {
    AdResult? result;
    unawaited(ads.show().then((r) => result = r));
    await tester.pump();
    unawaited(upToShown());
    await tester.pump(const Duration(minutes: 4));
    expect(result, isNull);
    // A second shown does not buy more time.
    unawaited(native.send('shown'));
    await tester.pump(const Duration(minutes: 1));
    expect(result, AdResult.failed);
    unawaited(native.send('closed', {'rewarded': true}));
    await tester.pump();
    expect(result, AdResult.failed);
    expect(native.calls, ['load 1', 'show 1']);
  });

  test('earned opens the case for good, also after a restart', () async {
    final root = Directory.systemTemp.createTempSync('adivery');
    addTearDown(() => root.deleteSync(recursive: true));
    Future<CaseAccess> open() => CaseAccess.open(
      rules: const AccessRules({'locked'}),
      unlocks: UnlockFiles(SaveFiles(root.path)),
      ads: ads,
      caseIds: ['locked'],
    );
    final access = await open();
    Future<WatchResult> watch(bool rewarded, {int completed = 1}) async {
      final result = access.watchAd('locked');
      await pumpUntil(
        () => native.calls.lastOrNull?.startsWith('load') ?? false,
      );
      await upToShown();
      await native.send('closed', {
        'rewarded': rewarded,
        'players': 1,
        'completed': completed,
      });
      return result;
    }

    expect(await watch(false), WatchResult.dismissed);
    expect((await open()).stateOf('locked'), isA<CaseLocked>());
    native.calls.clear();
    // The SDK's reward alone, for a video that did not complete.
    expect(await watch(true, completed: 0), WatchResult.dismissed);
    expect((await open()).stateOf('locked'), isA<CaseLocked>());
    native.calls.clear();
    expect(await watch(true), WatchResult.unlocked);

    // Started again, offline: no native side.
    native.remove();
    expect((await open()).stateOf('locked'), isA<CaseOpen>());
  });
}
