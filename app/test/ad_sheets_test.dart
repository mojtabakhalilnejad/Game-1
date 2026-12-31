/// Consent, the wait and the test panel, with an invented case.
library;

import 'dart:async';

import 'package:detective_billing/detective_billing.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/access/adivery_ads.dart';
import 'package:game_app/access/consent_ads.dart';
import 'package:game_app/main.dart';
import 'package:game_app/proof/ad_test_panel.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'ad_support.dart';
import 'case_unlock_test.dart' show Phone, startButton, unlockButton;
import 'play_support.dart';
import 'support.dart';

final accept = find.text(Strings.adConsentAccept);
final decline = find.text(Strings.adConsentDecline);
final consent = find.text(Strings.adConsentTitle);
final fetching = find.text(Strings.adFetching);

void main() {
  setUpAll(loadFonts);
  late FakeNative native;
  late RewardedAds ads;

  setUp(() {
    native = FakeNative();
    ads = ConsentAds(AdiveryAds());
  });
  tearDown(() => native.remove());

  Future<Phone> start(
    WidgetTester tester, {
    double width = 360,
    double height = 720,
    double scale = 1,
  }) async {
    setScreen(tester, width, height: height, textScale: scale);
    reduceMotion(tester);
    final device = Phone();
    await device.start(tester, ads);
    return device;
  }

  /// Builds the sheet, then lets its double tap guard run out.
  Future<void> pastGuard(WidgetTester tester) async {
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
  }

  Future<void> ask(WidgetTester tester) async {
    await tester.ensureVisible(unlockButton);
    await tester.tap(unlockButton);
    await pastGuard(tester);
  }

  Future<void> press(WidgetTester tester, Finder finder) async {
    await tester.tap(finder);
    await tester.pumpAndSettle();
  }

  Future<void> event(
    WidgetTester tester,
    String name, [
    Map<String, Object?> extra = const {},
  ]) async {
    await native.send(name, extra);
    await tester.pumpAndSettle();
  }

  testWidgets('every way of declining calls nothing native', (tester) async {
    await start(tester);
    for (final leave in [
      () => press(tester, decline),
      () async {
        await tester.binding.handlePopRoute();
        await tester.pumpAndSettle();
      },
      () async {
        await tester.tapAt(const Offset(20, 20));
        await tester.pumpAndSettle();
      },
    ]) {
      await ask(tester);
      expect(consent, findsOneWidget);
      await leave();
      expect(consent, findsNothing);
      expect(find.text(Strings.adDeclined), findsOneWidget);
      expect(find.text(Strings.adDismissed), findsNothing);
      expect(startButton, findsNothing);
    }
    expect(native.calls, isEmpty);
  });

  testWidgets('the card speaks of an ad only after consent', (tester) async {
    await start(tester);
    await ask(tester);
    expect(find.text(Strings.adShowing), findsNothing);
    expect(unlockButton, findsOneWidget);
    await press(tester, accept);
    expect(find.text(Strings.adShowing), findsOneWidget);
    await press(tester, find.text(Strings.cancel));
  });

  testWidgets('the policy address is on the sheet, left to right', (
    tester,
  ) async {
    final handle = tester.ensureSemantics();
    await start(tester, width: 320, scale: 1.3);
    await ask(tester);
    // In sight at once, without scrolling.
    final address = find.byType(SelectableText);
    final shown = tester.widget<SelectableText>(address);
    expect(shown.data, 'https://docs.adivery.ir/privacy-policy');
    expect(shown.textDirection, TextDirection.ltr);
    expect(address.hitTestable(), findsOneWidget);
    expect(find.text(Strings.adPrivacyLabel), findsOneWidget);
    expect(find.text(Strings.adConsentStays), findsOneWidget);
    await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
    await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
    for (final choice in [accept, decline]) {
      expect(choice.hitTestable(), findsOneWidget);
    }
    await press(tester, decline);
    handle.dispose();
  });

  testWidgets('asked every time; an early or double tap is safe', (
    tester,
  ) async {
    await start(tester);
    await tester.tap(unlockButton);
    await tester.pump();
    await tester.tap(accept);
    await tester.pump(const Duration(milliseconds: 400));
    expect(consent, findsOneWidget);
    expect(native.calls, isEmpty);

    await tester.tap(accept);
    await tester.tap(accept, warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(native.calls, ['load 1']);
    expect(fetching, findsOneWidget);
    await event(tester, 'error');
    expect(fetching, findsNothing);
    expect(find.text(Strings.adUnavailable), findsOneWidget);

    await ask(tester);
    expect(consent, findsOneWidget);
    await press(tester, decline);
  });

  testWidgets('watched to the end: the sheet goes and the case opens', (
    tester,
  ) async {
    await start(tester);
    await ask(tester);
    await press(tester, accept);
    await event(tester, 'loaded');
    expect(fetching, findsOneWidget);
    await event(tester, 'shown');
    expect(fetching, findsNothing);
    expect(startButton, findsNothing);
    await event(tester, 'closed', {'rewarded': true});
    expect(startButton, findsOneWidget);
    expect(find.text(Strings.caseUnlocked), findsOneWidget);
    expect(native.calls, ['load 1', 'show 1']);
  });

  testWidgets('cancel and back while fetching give up', (tester) async {
    await start(tester);
    for (final (number, leave) in [
      (1, () => press(tester, find.text(Strings.cancel))),
      (
        2,
        () async {
          await tester.binding.handlePopRoute();
          await tester.pumpAndSettle();
        },
      ),
    ]) {
      await ask(tester);
      await press(tester, accept);
      // A tap outside does not give up.
      await tester.tapAt(const Offset(20, 20));
      await tester.pumpAndSettle();
      expect(fetching, findsOneWidget);
      native.calls.clear();
      await leave();
      expect(fetching, findsNothing);
      expect(native.calls, ['cancel $number']);
      await event(tester, 'loaded');
      expect(native.calls, ['cancel $number']);
      expect(find.text(Strings.adDismissed), findsOneWidget);
      expect(startButton, findsNothing);
    }
  });

  testWidgets('the fetch times out', (tester) async {
    await start(tester);
    await ask(tester);
    await press(tester, accept);
    await tester.pump(const Duration(seconds: 30));
    await tester.pumpAndSettle();
    expect(fetching, findsNothing);
    expect(find.text(Strings.adUnavailable), findsOneWidget);
    expect(native.calls, ['load 1', 'cancel 1']);
  });

  testWidgets('both choices are on a small screen with large text', (
    tester,
  ) async {
    final handle = tester.ensureSemantics();
    await start(tester, width: 320, height: 480, scale: 1.3);
    await ask(tester);
    for (final choice in [accept, decline]) {
      expect(choice.hitTestable(), findsOneWidget);
    }
    await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
    await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
    expect(tester.takeException(), isNull);
    await press(tester, decline);
    handle.dispose();
  });

  for (final (width, scale) in [(320.0, 1.3), (480.0, 1.0)]) {
    testWidgets('the sheets at $width', (tester) async {
      final handle = tester.ensureSemantics();
      await start(tester, width: width, scale: scale);
      Future<void> golden(String name) => expectLater(
        find.byType(MaterialApp),
        matchesGoldenFile('goldens/screens/$name.png'),
      );
      await ask(tester);
      // The scrollbar fades in.
      await tester.pumpAndSettle();
      await golden('ad_consent_${width.round()}');
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      await press(tester, accept);
      await golden('ad_fetching_${width.round()}');
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await press(tester, find.text(Strings.cancel));
      expect(tester.takeException(), isNull);
      handle.dispose();
    });
  }

  testWidgets('the test panel says each result', (tester) async {
    final handle = tester.ensureSemantics();
    setScreen(tester, 320, textScale: 1.3);
    reduceMotion(tester);
    await tester.pumpWidget(
      MainApp(adTest: true, developerTools: false, load: () async => []),
    );
    await tester.pumpAndSettle();
    expect(find.byType(AdTestPanel), findsOneWidget);
    // The app's own provider, as the flavor has it.
    final button = find.text(Strings.adTest);
    Future<void> run() async {
      await tester.tap(button);
      await pastGuard(tester);
    }

    Future<void> says(String name) async {
      expect(find.text('AdResult: $name'), findsOneWidget);
      expect(find.bySemanticsLabel('AdResult: $name'), findsOneWidget);
    }

    await run();
    await press(tester, decline);
    await says('declined');
    await run();
    expect(find.textContaining('AdResult'), findsNothing);
    await press(tester, accept);
    await event(tester, 'error');
    await says('unavailable');
    await run();
    await press(tester, accept);
    await event(tester, 'loaded');
    await event(tester, 'shown');
    await event(tester, 'closed', {'rewarded': true});
    await says('earned');
    expect(find.text(Strings.adRestart), findsNothing);

    // One ad in a process: no sheet, nothing native, and then no button.
    native.calls.clear();
    await tester.tap(button);
    await tester.pumpAndSettle();
    await says('restartNeeded');
    expect(consent, findsNothing);
    expect(native.calls, isEmpty);
    expect(find.text(Strings.adRestart), findsOneWidget);
    expect(button, findsNothing);
    expect(tester.takeException(), isNull);
    handle.dispose();
  });

  for (final (name, events) in [
    ('closed without a reward', ['closed']),
    ('with no result', <String>[]),
  ]) {
    testWidgets('a shown ad $name: restart, and no button', (tester) async {
      await start(tester);
      await ask(tester);
      await press(tester, accept);
      await event(tester, 'loaded');
      await event(tester, 'shown');
      for (final sent in events) {
        await event(tester, sent, {'rewarded': false});
      }
      await tester.pump(const Duration(minutes: 5));
      await tester.pumpAndSettle();
      expect(find.text(Strings.adRestart), findsOneWidget);
      expect(find.text(Strings.caseLocked), findsOneWidget);
      expect(unlockButton, findsNothing);
      expect(startButton, findsNothing);
      expect(native.calls, ['load 1', 'show 1']);
    });
  }

  testWidgets('after a rebuild, load says the ad was shown', (tester) async {
    native.answers['load'] = () async => adsSpent;
    await start(tester);
    await ask(tester);
    await press(tester, accept);
    expect(fetching, findsNothing);
    expect(find.text(Strings.adRestart), findsOneWidget);
    expect(unlockButton, findsNothing);
    expect(startButton, findsNothing);
    expect(native.calls, ['load 1', 'cancel 1']);
  });

  testWidgets('known to be spent: refused with no consent sheet', (
    tester,
  ) async {
    final adapter = AdiveryAds();
    ads = ConsentAds(adapter);
    native.answers['load'] = () async => adsSpent;
    unawaited(adapter.show());
    await tester.pumpAndSettle();
    native.calls.clear();
    await start(tester);
    await ask(tester);
    expect(consent, findsNothing);
    expect(find.text(Strings.adRestart), findsOneWidget);
    expect(unlockButton, findsNothing);
    expect(native.calls, isEmpty);
  });

  testWidgets('other flavors have no test panel', (tester) async {
    setScreen(tester, 360);
    await tester.pumpWidget(
      MainApp(developerTools: false, load: () async => []),
    );
    await tester.pumpAndSettle();
    expect(find.byType(AdTestPanel), findsNothing);
    expect(find.text(Strings.adTest), findsNothing);
    expect(native.calls, isEmpty);
  });
}
