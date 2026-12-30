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
    Future<AdResult> after(void Function(AdAttempt ad) calls) {
      final attempt = AdAttempt();
      calls(attempt);
      return attempt.result;
    }

    test('keeps the first deciding call', () async {
      expect(
        await after(
          (ad) => ad
            ..shown()
            ..reward()
            ..reward()
            ..closed()
            ..failed(),
        ),
        AdResult.earned,
      );
      expect(
        await after(
          (ad) => ad
            ..shown()
            ..closed()
            ..reward(),
        ),
        AdResult.dismissed,
      );
      expect(await after((ad) => ad.unavailable()), AdResult.unavailable);
      expect(await after((ad) => ad.failed()), AdResult.failed);
    });

    test('times out while loading and while shown', () async {
      const short = Duration(milliseconds: 5);
      final loading = AdAttempt(loadTimeout: short);
      expect(await loading.result, AdResult.unavailable);
      expect(loading.isDone, isTrue);
      loading
        ..shown()
        ..reward();
      expect(await loading.result, AdResult.unavailable);

      final showing = AdAttempt(showTimeout: short)..shown();
      expect(await showing.result, AdResult.failed);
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
