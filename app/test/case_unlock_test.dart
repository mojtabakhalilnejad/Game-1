/// A locked case in the interface (ADR 0004), with an invented case.
library;

import 'dart:async';
import 'dart:io';

import 'package:detective_billing/detective_billing.dart';
import 'package:detective_billing/fake_ads.dart';
import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
// To write a file as a newer app would.
// ignore: implementation_imports
import 'package:detective_engine/src/save.dart' show signJson;
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/access/case_access.dart';
import 'package:game_app/access/stand_in_ad.dart';
import 'package:game_app/ui/game_app.dart';
import 'package:game_app/ui/home_screen.dart';
import 'package:game_app/ui/play/case_screen.dart';
import 'package:game_app/ui/play/case_view.dart';
import 'package:game_app/ui/play/intro_screen.dart';
import 'package:game_app/ui/play/puzzle_screen.dart';
import 'package:game_app/ui/session/case_bundle.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/session/player_profile.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'play_support.dart';
import 'support.dart';

const id = 'fx_case';

CaseBundle invented() => CaseBundle.parse(
  caseJson: File('../packages/engine/test/fixtures/scenarios/basic.json')
      .readAsStringSync(),
  localeJson:
      '{"t.title": "پروندهٔ ساختگی", '
      '"t.summary": "خلاصه‌ای ساختگی با واژهٔ Latin در میانهٔ متن."}',
);

/// A disk whose reads can be made to fail.
class Unreadable extends MemoryFileSystem {
  bool noReads = false;

  @override
  Future<List<int>?> read(String path) => noReads
      ? Future.error(const FileSystemException('no (test)'))
      : super.read(path);
}

/// The phone: what stays on disk while the app is started again and again.
class Phone {
  final files = Unreadable();
  late GameSession session;
  late CaseAccess access;

  SaveFiles saves() => SaveFiles('root', files: files, worker: runHere);

  Future<List<GameSession>> load(RewardedAds ads, AccessRules rules) async {
    final shared = saves();
    access = await CaseAccess.open(
      rules: rules,
      unlocks: UnlockFiles(shared),
      ads: ads,
      caseIds: [id],
    );
    return [
      session = GameSession(
        invented(),
        shared,
        profile: PlayerProfile(shared, now: () => testNow),
        access: access,
      ),
    ];
  }

  Future<void> start(
    WidgetTester tester,
    RewardedAds ads, {
    AccessRules rules = const AccessRules({id}),
  }) async {
    await tester.pumpWidget(
      GameApp(
        key: UniqueKey(),
        home: HomeScreen(load: () => load(ads, rules)),
      ),
    );
    await tester.pumpAndSettle();
  }
}

final unlockButton = find.text(Strings.unlockWithAd);
final startButton = find.text(Strings.startCase);

Future<void> tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  setUpAll(loadFonts);

  Phone phone(WidgetTester tester, {double width = 360, double scale = 1}) {
    setScreen(tester, width, textScale: scale);
    reduceMotion(tester);
    return Phone();
  }

  testWidgets('each outcome is said, and the same button tries again', (
    tester,
  ) async {
    final device = phone(tester);
    final ads = FakeRewardedAds(
      script: [AdResult.dismissed, AdResult.unavailable, AdResult.failed],
    );
    await device.start(tester, ads);
    expect(find.text(Strings.caseLocked), findsOneWidget);
    expect(find.text(Strings.unlockExplain), findsOneWidget);
    expect(startButton, findsNothing);
    expect(find.text(Strings.help), findsNothing);
    for (final message in [
      Strings.adDismissed,
      Strings.adUnavailable,
      Strings.adFailed,
    ]) {
      await tap(tester, unlockButton);
      expect(find.text(message), findsOneWidget);
      expect(startButton, findsNothing);
    }
    await tap(tester, unlockButton);
    expect(find.text(Strings.caseUnlocked), findsOneWidget);
    expect(startButton, findsOneWidget);
    // It does not go into the story by itself.
    expect(find.byType(IntroScreen), findsNothing);
    expect(find.byType(CaseScreen), findsNothing);
    expect(ads.shows, 4);
  });

  testWidgets('during the ad: one ad, back and resume are harmless', (
    tester,
  ) async {
    final device = phone(tester);
    final gate = Completer<void>();
    final ads = FakeRewardedAds(wait: () => gate.future);
    await device.start(tester, ads);
    await tester.tap(unlockButton);
    await tester.tap(unlockButton);
    await tester.pump();
    final button = find.ancestor(
      of: find.text(Strings.adShowing),
      matching: find.bySubtype<FilledButton>(),
    );
    expect(tester.widget<FilledButton>(button).onPressed, isNull);
    leaveApp(tester);
    returnToApp(tester);
    await tester.pumpAndSettle();
    expect(find.text(Strings.adShowing), findsOneWidget);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    gate.complete();
    await tester.pumpAndSettle();
    expect(startButton, findsOneWidget);
    expect(ads.shows, 1);
  });

  testWidgets('killed during the ad it stays locked; after it, open', (
    tester,
  ) async {
    final device = phone(tester);
    await device.start(
      tester,
      FakeRewardedAds(wait: () => Completer<void>().future),
    );
    await tester.tap(unlockButton);
    await tester.pump();

    final second = FakeRewardedAds();
    await device.start(tester, second);
    expect(find.text(Strings.caseLocked), findsOneWidget);
    await tap(tester, unlockButton);
    expect(second.shows, 1);

    // Started again, and with the personal record deleted.
    final third = FakeRewardedAds();
    await PlayerProfile(device.saves()).delete();
    await device.start(tester, third);
    expect(startButton, findsOneWidget);
    expect(find.text(Strings.caseUnlocked), findsNothing);
    expect(third.shows, 0);
  });

  testWidgets('a played case is open, and no way on asks for an ad', (
    tester,
  ) async {
    final device = phone(tester);
    final bundle = invented();
    final (:playthrough, result: _) = Playthrough.start(bundle.engine)
        .apply(const Continue());
    await device.saves().save(bundle.scenario, playthrough);
    final ads = FakeRewardedAds();
    await device.start(tester, ads);
    expect(find.text(Strings.caseLocked), findsNothing);
    await tap(tester, find.text(Strings.continueCase));
    expect(find.byType(CaseScreen, skipOffstage: false), findsOneWidget);
    expect(await device.session.startOver(), isTrue);
    await tester.pumpAndSettle();
    expect(ads.shows, 0);
  });

  testWidgets('no session or route plays a locked case', (tester) async {
    final device = phone(tester);
    await device.start(tester, FakeRewardedAds());
    final session = device.session;
    await session.open();
    await session.retry();
    expect(session.state, isA<SessionLoading>());
    expect(await session.startOver(), isFalse);
    expect(session.apply(const Continue(), step: 0), isNull);
    final context = tester.element(unlockButton);
    final view = CaseView(session, puzzleScreen);
    openCase(context, view);
    openIntro(context, view, start: true);
    await tester.pumpAndSettle();
    expect(find.byType(CaseScreen), findsNothing);
    expect(find.byType(IntroScreen), findsNothing);
    expect(device.files.saved, isEmpty);
  });

  testWidgets('an unlock that was not written opens, and says so', (
    tester,
  ) async {
    final device = phone(tester);
    final ads = FakeRewardedAds();
    await device.start(tester, ads);
    device.files.failing = true;
    await tap(tester, unlockButton);
    expect(find.text(Strings.unlockNotStored), findsOneWidget);
    expect(startButton, findsOneWidget);
    // Tried again when the app comes back.
    device.files.failing = false;
    leaveApp(tester);
    returnToApp(tester);
    await tester.pumpAndSettle();
    expect(find.text(Strings.unlockNotStored), findsNothing);
    expect(ads.shows, 1);
  });

  for (final (name, rules, message) in [
    ('bad rules', const AccessRules.invalid('bad'), Strings.accessBadRules),
    ('newer file', const AccessRules({id}), Strings.accessNewer),
  ]) {
    testWidgets('$name: a text and no ad', (tester) async {
      final device = phone(tester, width: 320, scale: 1.3);
      if (name == 'newer file') {
        device.files.saved['root/unlocks.json'] = signJson({
          'format': 99,
          'unlocked': <String, Object?>{},
        });
      }
      await device.start(tester, FakeRewardedAds(), rules: rules);
      expect(find.text(message), findsOneWidget);
      expect(unlockButton, findsNothing);
      expect(startButton, findsNothing);
      expect(find.text(Strings.retry), findsNothing);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('unreadable: a text, no ad, and retry reads again', (
    tester,
  ) async {
    final handle = tester.ensureSemantics();
    final device = phone(tester, width: 320, scale: 1.3);
    device.files.noReads = true;
    final ads = FakeRewardedAds();
    await device.start(tester, ads);
    expect(find.text(Strings.accessUnreadable), findsOneWidget);
    expect(unlockButton, findsNothing);
    expect(startButton, findsNothing);
    await expectLater(tester, meetsGuideline(androidTapTargetGuideline));

    // Still unreadable, so it says the same.
    await tap(tester, find.text(Strings.retry));
    expect(find.text(Strings.accessUnreadable), findsOneWidget);

    device.files.noReads = false;
    await tap(tester, find.text(Strings.retry));
    expect(find.text(Strings.accessUnreadable), findsNothing);
    expect(unlockButton, findsOneWidget);
    expect(ads.shows, 0);
    expect(tester.takeException(), isNull);
    handle.dispose();
  });

  testWidgets('the stand-in ad says what it is and can be left', (
    tester,
  ) async {
    final device = phone(tester, width: 320, scale: 1.3);
    await device.start(tester, const StandInAds());
    for (final leave in [
      () => tap(tester, find.text(Strings.standInAdClose)),
      () async {
        await tester.binding.handlePopRoute();
        await tester.pumpAndSettle();
      },
    ]) {
      await tap(tester, unlockButton);
      expect(find.text(Strings.standInAd), findsOneWidget);
      await leave();
      expect(find.text(Strings.adDismissed), findsOneWidget);
    }
    await tap(tester, unlockButton);
    await tap(tester, find.text(Strings.standInAdFinish));
    expect(startButton, findsOneWidget);
  });

  testWidgets('the personal record with a locked case', (tester) async {
    final device = phone(tester);
    await device.start(tester, FakeRewardedAds());
    await tester.tap(find.byTooltip(Strings.profileTitle));
    await tester.pumpAndSettle();
    expect(find.text(Strings.noResultsTitle), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  for (final (width, scale) in [(320.0, 1.3), (480.0, 1.0)]) {
    testWidgets('the locked card at $width', (tester) async {
      final handle = tester.ensureSemantics();
      final device = phone(tester, width: width, scale: scale);
      await device.start(tester, FakeRewardedAds(then: AdResult.unavailable));
      Future<void> golden(String name) => expectLater(
        find.byType(MaterialApp),
        matchesGoldenFile('goldens/screens/$name.png'),
      );
      await golden('locked_${width.round()}');
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      await tap(tester, unlockButton);
      await golden('locked_unavailable_${width.round()}');
      handle.dispose();
    });
  }
}
