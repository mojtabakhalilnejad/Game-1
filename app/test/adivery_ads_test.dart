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

  for (final (name, events) in [
    ('at once', <String>[]),
    ('after loaded', ['loaded']),
    ('after a shown nobody asked for', ['shown']),
  ]) {
    test('closed with a reward before shown, $name', () async {
      final result = await run(() async {
        for (final event in events) {
          await native.send(event);
        }
        await native.send('closed', {'rewarded': true});
      });
      expect(result, AdResult.unavailable);
    });
  }

  test('an error before shown is unavailable, after it failed', () async {
    expect(
      await run(() => native.send('error', {'reason': 'offline'})),
      AdResult.unavailable,
    );
    await pump();
    expect(native.calls, ['load 1', 'cancel 1']);
    expect(
      await run(() async {
        await upToShown();
        await native.send('error');
        await native.send('closed', {'rewarded': true});
      }),
      AdResult.failed,
    );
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

  for (final method in ['load', 'show']) {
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
      });
    }
  }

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
    expect(native.calls, ['load 1', 'show 1', 'cancel 1']);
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
    expect(native.calls.last, 'cancel 1');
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
    Future<WatchResult> watch(bool rewarded) async {
      final result = access.watchAd('locked');
      await pumpUntil(
        () => native.calls.lastOrNull?.startsWith('load') ?? false,
      );
      await upToShown();
      await native.send('closed', {'rewarded': rewarded});
      return result;
    }

    expect(await watch(false), WatchResult.dismissed);
    expect((await open()).stateOf('locked'), isA<CaseLocked>());
    native.calls.clear();
    expect(await watch(true), WatchResult.unlocked);

    // Started again, offline: no native side.
    native.remove();
    expect((await open()).stateOf('locked'), isA<CaseOpen>());
  });
}
