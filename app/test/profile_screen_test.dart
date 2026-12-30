/// The record screen's states, and the report card's line about the record.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
// Only to write a file as a newer app would.
import 'package:detective_engine/src/save.dart' show signJson;
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/display_text.dart';
import 'package:game_app/ui/profile_screen.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/session/player_profile.dart';
import 'package:game_app/ui/session/record_standing.dart';
import 'package:game_app/ui/strings.dart';
import 'package:game_app/ui/theme/theme.dart';
import 'package:material_ui/material_ui.dart';

import 'case_support.dart';
import 'play_support.dart';
import 'support.dart';

/// One character of seven code points, joined.
const family = '\u{1F468}\u200D\u{1F469}\u200D\u{1F467}\u200D\u{1F466}';

class _Unreadable extends MemoryFileSystem {
  bool unreadable = false;

  @override
  Future<List<int>?> read(String path) {
    if (unreadable && path.endsWith('profile.json')) {
      throw FileSystemException('denied (test)', path);
    }
    return super.read(path);
  }
}

Playthrough finished(Game game, {String id = 'run-1', bool perfect = false}) {
  if (perfect) {
    return playUntil(
      Playthrough.start(game.bundle.engine, runId: id),
      (g) => game.bundle.scenario.nodes[g.state.nodeId] is EndingNode,
    );
  }
  return partialGame(game.bundle, runId: id);
}

Future<void> openProfile(WidgetTester tester, Game game) async {
  await game.start(tester);
  await tester.tap(find.byTooltip(Strings.profileTitle));
  await tester.pumpAndSettle();
}

/// The list is lazy: bring [finder] into it.
Future<void> reveal(WidgetTester tester, Finder finder) async {
  await tester.scrollUntilVisible(
    finder,
    200,
    scrollable: find
        .descendant(
          of: find.byType(ProfileScreen),
          matching: find.byType(Scrollable),
        )
        .first,
  );
  await tester.pumpAndSettle();
}

Future<void> tapText(WidgetTester tester, String text) async {
  await reveal(tester, find.text(text));
  await tester.tap(find.text(text));
  await tester.pumpAndSettle();
}

void main() {
  setUpAll(loadFonts);

  Game newGame(
    WidgetTester tester, {
    MemoryFileSystem? files,
    double width = 360,
    double height = 720,
    double textScale = 1,
  }) {
    setScreen(tester, width, height: height, textScale: textScale);
    reduceMotion(tester);
    return Game(files: files);
  }

  test('a day is year first, in Persian digits, isolated', () {
    expect(formatDay(testNow), '\u2066۲۰۲۶/۱۲/۳۰\u2069');
    expect(formatDay('not a time'), isNull);
  });

  testWidgets('nothing yet', (tester) async {
    final game = newGame(tester);
    await openProfile(tester, game);
    expect(find.text(Strings.onThisPhone), findsOneWidget);
    expect(find.text(Strings.nicknameHint), findsOneWidget);
    expect(find.text(Strings.noResultsTitle), findsOneWidget);
    expect(find.text(Strings.bestHeading), findsNothing);
    expect(find.text(Strings.deleteProfile), findsNothing);
    await expectLater(
      find.byType(MaterialApp),
      matchesGoldenFile('goldens/screens/profile_empty_360.png'),
    );
  });

  testWidgets('one case: best with sections, history, no total', (
    tester,
  ) async {
    final game = newGame(tester, height: 1500);
    final run = finished(game);
    await game.save(run);
    await openProfile(tester, game);

    final score = scoreOf(run) as Scored;
    expect(find.text(Strings.outOf(score.total, scoreTotal)), findsOneWidget);
    for (final section in score.sections) {
      expect(find.text(game.text(section.titleKey)), findsOneWidget);
    }
    final scenario = game.bundle.scenario;
    final reached = (scenario.nodes[run.state.nodeId]! as EndingNode).ending;
    for (final MapEntry(:key, :value) in scenario.endings.entries) {
      expect(
        find.text(Strings.ending(game.text(value.titleKey))),
        key == reached ? findsOneWidget : findsNothing,
      );
    }
    // Nothing of what was missed: no criterion's line.
    for (final criterion in score.sections.expand((s) => s.criteria)) {
      for (final key in [criterion.metKey, criterion.missedKey].nonNulls) {
        expect(find.text(game.text(key)), findsNothing);
      }
    }
    expect(find.text(Strings.finishedOn(formatDay(testNow)!)), findsOneWidget);
    expect(
      find.text(Strings.caseVersion(scenario.info.version)),
      findsOneWidget,
    );
    expect(find.textContaining('جمع بهترین'), findsNothing);
    expect(find.textContaining('میانگین'), findsNothing);
    expect(find.text(Strings.deleteProfile), findsOneWidget);
    await expectLater(
      find.byType(MaterialApp),
      matchesGoldenFile('goldens/screens/profile_360.png'),
    );
  });

  testWidgets('a run across an update is shown as not counted', (tester) async {
    setScreen(tester, 360, height: 1600);
    reduceMotion(tester);
    final old = Game();
    await old.save(finished(old));
    final game = Game(files: old.files, bundle: caseBundle(newerCaseJson()));
    final line = Strings.doesNotCount(NotCounted.versionsChanged);

    // The report card says it once.
    await game.openCase(tester);
    await tester.scrollUntilVisible(find.text(line), 200);
    expect(find.text(line), findsOneWidget);

    await openProfile(tester, game);
    expect(find.text(line), findsOneWidget);
    expect(find.text(Strings.noBest), findsOneWidget);
    expect(line, startsWith('این دور در کارنامهٔ شخصی شما حساب نمی‌شود'));
  });

  testWidgets('results lost', (tester) async {
    final game = newGame(tester);
    // A profile first, as the app always writes one before any result.
    await PlayerProfile(SaveFiles('root', files: game.files, worker: runHere))
        .setNickname('name');
    game.files.saved['root/results.json'] = utf8.encode('broken');
    await openProfile(tester, game);
    expect(find.text(Strings.noResultsTitle), findsNothing);
    expect(find.text(Strings.resultsLost), findsOneWidget);
    expect(find.text(Strings.profileLost), findsNothing);
  });

  testWidgets('a damaged profile file', (tester) async {
    final game = newGame(tester);
    game.files.saved['root/profile.json'] = utf8.encode('broken');
    await openProfile(tester, game);
    expect(find.text(Strings.profileLost), findsOneWidget);
    expect(find.byType(TextField), findsOneWidget);
  });

  testWidgets('a profile that cannot be read now, then can', (tester) async {
    final files = _Unreadable()..unreadable = true;
    final game = newGame(tester, files: files);
    await openProfile(tester, game);
    expect(find.text(Strings.profileUnreadable), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
    expect(find.text(Strings.deleteProfile), findsNothing);
    files.unreadable = false;
    await tapText(tester, Strings.retry);
    expect(find.byType(TextField), findsOneWidget);
  });

  testWidgets('a profile of a newer app', (tester) async {
    final game = newGame(tester);
    game.files.saved['root/profile.json'] = signJson({'format': 2});
    await openProfile(tester, game);
    expect(find.text(Strings.profileNewer), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
  });

  group('nickname', () {
    Future<String?> stored(Game game) async =>
        (await game.profile.read()).nickname;

    Future<void> enter(WidgetTester tester, String text) async {
      await tester.enterText(find.byType(TextField), text);
      await tester.pumpAndSettle();
    }

    testWidgets('saved once on a double tap, kept, and removed', (
      tester,
    ) async {
      final game = newGame(tester);
      await openProfile(tester, game);
      await enter(tester, '  سایه‌نویس  ');
      await tester.tap(find.text(Strings.saveNickname));
      await tester.tap(find.text(Strings.saveNickname));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(await stored(game), 'سایه‌نویس');
      expect(find.text(Strings.nicknameSaved), findsOneWidget);

      await openProfile(tester, game);
      expect(find.widgetWithText(TextField, 'سایه‌نویس'), findsOneWidget);
      await enter(tester, '');
      await tester.tap(find.text(Strings.saveNickname));
      await tester.pumpAndSettle();
      expect(await stored(game), isNull);
    });

    testWidgets('long, with joined characters, is cut at 24', (tester) async {
      final game = newGame(tester, width: 320, textScale: 2);
      await openProfile(tester, game);
      await reveal(tester, find.byType(TextField));
      await enter(tester, family * 30);
      expect(find.text(Strings.characterCount(24, 24)), findsOneWidget);
      await tapText(tester, Strings.saveNickname);
      expect(await stored(game), family * 24);
      expect(tester.takeException(), isNull);
    });

    testWidgets('a direction mark is refused and said so', (tester) async {
      final game = newGame(tester);
      await openProfile(tester, game);
      await enter(tester, 'a\u202Eb');
      await tester.tap(find.text(Strings.saveNickname));
      await tester.pumpAndSettle();
      expect(find.text(Strings.nicknameInvalid), findsOneWidget);
      expect(await stored(game), isNull);
    });
  });

  group('deletion', () {
    Future<Game> withResult(WidgetTester tester) async {
      final game = newGame(tester);
      await game.save(finished(game));
      await openProfile(tester, game);
      await tester.enterText(find.byType(TextField), 'name');
      await tester.tap(find.text(Strings.saveNickname));
      await tester.pumpAndSettle();
      return game;
    }

    testWidgets('cancelled keeps everything', (tester) async {
      final game = await withResult(tester);
      await tapText(tester, Strings.deleteProfile);
      expect(find.text(Strings.deleteExplain), findsOneWidget);
      // Outside the dialog does nothing.
      await tester.tapAt(const Offset(5, 5));
      await tester.pumpAndSettle();
      await tester.tap(find.text(Strings.cancel));
      await tester.tap(find.text(Strings.cancel), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(find.byType(ProfileScreen), findsOneWidget);
      final view = await game.profile.read();
      expect(view.results, hasLength(1));
      expect(view.nickname, 'name');
    });

    testWidgets('confirmed twice at once removes once and stays', (
      tester,
    ) async {
      final game = await withResult(tester);
      await reveal(tester, find.text(Strings.deleteProfile));
      await tester.tap(find.text(Strings.deleteProfile));
      await tester.tap(find.text(Strings.deleteProfile), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(find.text(Strings.deleteQuestion), findsOneWidget);
      await expectLater(
        find.byType(MaterialApp),
        matchesGoldenFile('goldens/screens/profile_delete_360.png'),
      );
      await tester.tap(find.text(Strings.delete));
      await tester.tap(find.text(Strings.delete), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.byType(ProfileScreen), findsOneWidget);
      final view = await game.profile.read();
      expect(view.results, isEmpty);
      expect(view.nickname, isNull);
      expect(find.widgetWithText(TextField, 'name'), findsNothing);
      expect(find.text(Strings.deleted), findsOneWidget);
      // The save stays, and its report card says why it does not count.
      expect(game.files.saved, contains(game.path('save.json')));
      await game.openCase(tester);
      await tester.scrollUntilVisible(
        find.text(Strings.doesNotCount(NotCounted.profileDeleted)),
        200,
      );
      expect((await game.profile.read()).results, isEmpty);
    });

    testWidgets('that fails says so and keeps the record', (tester) async {
      final game = await withResult(tester);
      game.files.failing = true;
      await tapText(tester, Strings.deleteProfile);
      await tester.tap(find.text(Strings.delete));
      await tester.pumpAndSettle();
      expect(find.text(Strings.deleteFailed), findsOneWidget);
      expect((await game.profile.read()).results, hasLength(1));
    });
  });

  group('the report card line', () {
    Future<void> ending(WidgetTester tester, Game game, String line) async {
      await game.openCase(tester);
      await tester.scrollUntilVisible(find.text(line), 200);
      expect(find.text(line), findsOneWidget);
    }

    testWidgets('a first score is a new best', (tester) async {
      final game = newGame(tester);
      await game.save(finished(game));
      await ending(tester, game, Strings.standingNewBest);
    });

    testWidgets('a result that could not be written says so', (tester) async {
      final game = newGame(tester);
      await game.save(finished(game));
      game.files.failing = true;
      await ending(tester, game, Strings.standingNotWritten);
    });

    test('equal, below and above the earlier best', () async {
      final game = Game();
      final low = finished(game, id: 'low');
      final high = finished(game, id: 'high', perfect: true);
      RunResult result(Playthrough run) =>
          resultOf(run, playerId: 'p', finishedAt: testNow)!;
      final again = finished(game, id: 'again');
      RecordStanding of(List<Playthrough> runs) => standingOf(
        ProfileView(results: [for (final run in runs) result(run)]),
        runs.last,
      );
      expect(of([low]), isA<NewBest>());
      expect(of([low, high]), isA<NewBest>());
      expect(of([low, again]), isA<EqualToBest>());
      expect(
        of([high, low]),
        isA<BelowBest>().having((s) => s.best, 'best', result(high).total),
      );
    });
  });

  /// Case 1 under other ids, as further cases would be.
  testWidgets('total from two cases, average from three', (tester) async {
    setScreen(tester, 360, height: 2400);
    final files = MemoryFileSystem();
    final saves = SaveFiles('root', files: files, worker: runHere);
    final profile = PlayerProfile(saves, now: () => testNow);
    final id = caseBundle().scenario.info.id;
    final sessions = [
      for (final other in [id, 'other_one', 'other_two'])
        GameSession(
          caseBundle(caseJson().replaceFirst('"id": "$id"', '"id": "$other"')),
          saves,
          profile: profile,
        ),
    ];
    var total = 0;
    for (final (i, session) in sessions.indexed) {
      var run = Playthrough.start(session.bundle.engine, runId: 'r$i');
      run = playUntil(
        run,
        (g) => session.bundle.scenario.nodes[g.state.nodeId] is EndingNode,
      );
      await profile.files.record(run);
      total += (scoreOf(run) as Scored).total;

      await tester.pumpWidget(
        MaterialApp(
          key: UniqueKey(),
          theme: buildInkTheme(),
          home: Directionality(
            textDirection: TextDirection.rtl,
            child: ProfileScreen(profile: profile, sessions: sessions),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text(Strings.totalOfBests(total)), findsOneWidget);
      expect(
        find.text(Strings.averageLater(3)),
        i < 2 ? findsOneWidget : findsNothing,
      );
    }
    expect(find.text(Strings.averageOfBests(total / 3)), findsOneWidget);
  });

  for (final width in [320.0, 360.0, 480.0]) {
    testWidgets('large text and touch targets at $width', (tester) async {
      final game = newGame(tester, width: width, textScale: 2);
      await game.save(finished(game));
      await openProfile(tester, game);
      for (final label in [Strings.saveNickname, Strings.deleteProfile]) {
        await reveal(tester, find.text(label));
        final button = find.ancestor(
          of: find.text(label),
          matching: find.byWidgetPredicate((w) => w is ButtonStyleButton),
        );
        expect(tester.getSize(button).height, greaterThanOrEqualTo(48));
      }
      expect(tester.takeException(), isNull);
    });
  }

  for (final scale in [1.0, 1.3]) {
    testWidgets('nickname after scrolling a small phone, text x$scale', (
      tester,
    ) async {
      setScreen(tester, 320, height: 534, textScale: scale);
      reduceMotion(tester);
      final old = Game();
      await old.save(finished(old));
      final game = Game(files: old.files, bundle: caseBundle(newerCaseJson()));
      await openProfile(tester, game);

      final list = find
          .descendant(
            of: find.byType(ProfileScreen),
            matching: find.byType(Scrollable),
          )
          .first;
      final field = find.byType(TextField);
      final save = find.widgetWithText(FilledButton, Strings.saveNickname);
      ScrollPosition position() => tester.state<ScrollableState>(list).position;
      bool whollyVisible(Finder finder) {
        if (finder.evaluate().isEmpty) return false;
        final view = tester.getRect(list);
        final rect = tester.getRect(finder);
        return rect.top >= view.top && rect.bottom <= view.bottom;
      }

      Future<void> toBottom() async {
        for (var i = 0; i < 50 && position().extentAfter > 0; i++) {
          await tester.drag(list, const Offset(0, -150));
          await tester.pumpAndSettle();
        }
        expect(position().extentAfter, 0);
      }

      Future<void> backTo(Finder finder) async {
        for (var i = 0; i < 100 && !whollyVisible(finder); i++) {
          await tester.drag(list, const Offset(0, 60));
          await tester.pumpAndSettle();
        }
        expect(whollyVisible(finder), isTrue);
      }

      Future<void> tapCentre(Finder finder) async {
        await tester.tapAt(tester.getCenter(finder));
        await tester.pumpAndSettle();
      }

      bool focused() => tester
          .state<EditableTextState>(find.byType(EditableText))
          .widget
          .focusNode
          .hasFocus;

      Future<void> typeAndSave(String name) async {
        expect(focused(), isTrue);
        // Into whatever has focus: `enterText` would give focus itself.
        tester.testTextInput.enterText(name);
        await tester.pumpAndSettle();
        await backTo(save);
        await tapCentre(save);
        expect((await game.profile.read()).nickname, name);
        expect(tester.takeException(), isNull);
      }

      await toBottom();
      expect(
        find.text(Strings.doesNotCount(NotCounted.versionsChanged)),
        findsOneWidget,
      );
      await backTo(field);
      await tapCentre(field);
      await typeAndSave('first');

      // With the keyboard up.
      FocusManager.instance.primaryFocus?.unfocus();
      tester.view.viewInsets = const FakeViewPadding(bottom: 250);
      await tester.pumpAndSettle();
      // Let the "saved" message leave, so that it covers nothing.
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      await toBottom();
      await backTo(field);
      await tapCentre(field);
      expect(tester.getRect(list).bottom, lessThanOrEqualTo(534 - 250));
      await typeAndSave('second');
    });
  }

  testWidgets('large text picture', (tester) async {
    final game = newGame(tester, height: 2600, textScale: 2);
    await game.save(finished(game));
    await openProfile(tester, game);
    expect(tester.takeException(), isNull);
    await expectLater(
      find.byType(MaterialApp),
      matchesGoldenFile('goldens/screens/profile_360_200.png'),
    );
  });
}
