import 'dart:async';

import 'package:detective_billing/detective_billing.dart';
import 'package:detective_billing/fake_ads.dart';
import 'package:test/test.dart';

void main() {
  const ids = ['case_a', 'case_b'];
  AccessRules parse(String? json) => AccessRules.parse(json, ids);

  test('a missing or empty file locks nothing', () {
    for (final json in [null, '{"access_version": 1, "locked": {}}']) {
      final rules = parse(json);
      expect(rules.locked, isEmpty);
      expect(rules.error, isNull);
    }
  });

  test('a locked case is read', () {
    final rules = parse(
      '{"access_version": 1, "locked": {"case_b": "rewarded_ad"}}',
    );
    expect(rules.locked, {'case_b'});
    expect(rules.error, isNull);
  });

  test('anything else is an error, and never throws', () {
    for (final json in [
      '',
      '[]',
      '{"locked": {}}',
      '{"access_version": 2, "locked": {}}',
      '{"access_version": 1.0, "locked": {}}',
      '{"access_version": 1, "locked": []}',
      '{"access_version": 1, "locked": {}, "more": 1}',
      '{"access_version": 1, "locked": {"case_c": "rewarded_ad"}}',
      '{"access_version": 1, "locked": {"case_a": "purchase"}}',
      '{"access_version": 1, "locked": {}, "locked": {}}',
      '[' * 100000,
    ]) {
      expect(parse(json).error, isNotNull, reason: json);
    }
  });

  group('an attempt', () {
    const here = 'unlock';
    late AdAttempts ads;
    setUp(() => ads = AdAttempts());

    test('keeps the first deciding report', () async {
      final first = ads.start(here)!;
      ads
        ..shown(here, first.token)
        ..reward(here, first.token)
        ..reward(here, first.token)
        ..closed(here, first.token)
        ..failed(here, first.token);
      expect(await first.result, AdResult.earned);

      for (final (report, result) in [
        (ads.closed, AdResult.dismissed),
        (ads.unavailable, AdResult.unavailable),
        (ads.failed, AdResult.failed),
      ]) {
        final attempt = ads.start(here)!;
        report(here, attempt.token);
        ads.reward(here, attempt.token);
        expect(await attempt.result, result);
      }
    });

    test('is the only one while undecided', () {
      final attempt = ads.start(here)!;
      expect(ads.start(here), isNull);
      expect(ads.start('other'), isNull);
      ads.closed(here, attempt.token);
      expect(ads.start(here), isNotNull);
    });

    test('ignores the reward of an earlier attempt', () async {
      final old = ads.start(here)!;
      ads.closed(here, old.token);
      final next = ads.start(here)!;
      ads
        ..shown(here, old.token)
        ..reward(here, old.token);
      expect(next.isDone, isFalse);
      ads.closed(here, next.token);
      expect(await next.result, AdResult.dismissed);
      expect(await old.result, AdResult.dismissed);
    });

    test('ignores another placement and another adapter', () async {
      final attempt = ads.start(here)!;
      final others = AdAttempts();
      final foreign = others.start(here)!;
      for (final report in [
        ads.shown,
        ads.reward,
        ads.closed,
        ads.unavailable,
        ads.failed,
      ]) {
        report('other', attempt.token);
        report(here, foreign.token);
      }
      expect(attempt.isDone, isFalse);
      ads.reward(here, attempt.token);
      expect(await attempt.result, AdResult.earned);
      expect(foreign.isDone, isFalse);
      others.closed(here, foreign.token);
    });

    test('times out while loading and while shown', () async {
      const short = Duration(milliseconds: 5);
      final loading = AdAttempts(loadTimeout: short);
      final first = loading.start(here)!;
      expect(await first.result, AdResult.unavailable);
      loading
        ..shown(here, first.token)
        ..reward(here, first.token);
      expect(await first.result, AdResult.unavailable);

      final showing = AdAttempts(showTimeout: short);
      final second = showing.start(here)!;
      showing.shown(here, second.token);
      expect(await second.result, AdResult.failed);
      final third = showing.start(here)!;
      showing.reward(here, second.token);
      expect(third.isDone, isFalse);
      showing.closed(here, third.token);
      expect(await third.result, AdResult.dismissed);
    });

    test('a repeated shown does not extend the show timeout', () async {
      final showing = AdAttempts(showTimeout: const Duration(milliseconds: 50));
      final attempt = showing.start(here)!;
      showing.shown(here, attempt.token);
      final repeats = Timer.periodic(
        const Duration(milliseconds: 5),
        (_) => showing.shown(here, attempt.token),
      );
      addTearDown(repeats.cancel);
      expect(
        await attempt.result.timeout(const Duration(seconds: 2)),
        AdResult.failed,
      );
    });
  });

  test('the fake follows its script and shows one ad at a time', () async {
    final gate = Completer<void>();
    final ads = FakeRewardedAds(
      script: [AdResult.dismissed, AdResult.failed],
      wait: () => gate.future,
    );
    final first = ads.show();
    expect(await ads.show(), AdResult.unavailable);
    gate.complete();
    expect(await first, AdResult.dismissed);
    expect(await ads.show(), AdResult.failed);
    expect(await ads.show(), AdResult.earned);
    expect(ads.shows, 3);
    expect(await const NoRewardedAds().show(), AdResult.unavailable);
  });
}
