import 'package:detective_engine/detective_engine.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/components/cards.dart';
import 'package:game_app/ui/components/message_bubble.dart';
import 'package:game_app/ui/play/evidence.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'case_support.dart';
import 'play_support.dart';
import 'puzzle_support.dart';
import 'support.dart';

/// Evidence, notebook and puzzles with case 1 text.
void main() {
  setUpAll(loadFonts);

  Future<void> golden(String name) => expectLater(
    find.byType(MaterialApp),
    matchesGoldenFile('goldens/screens/$name.png'),
  );

  Future<Game> at(
    WidgetTester tester,
    String puzzle,
    double width, {
    double height = 720,
    double textScale = 1,
  }) async {
    setScreen(tester, width, height: height, textScale: textScale);
    reduceMotion(tester);
    final game = Game(bundle: await bundledCase(tester));
    await game.save(atPuzzleId(game.bundle, puzzle));
    await game.openCase(tester);
    return game;
  }

  Future<void> puzzle(WidgetTester tester) =>
      tapAndSettle(tester, find.text(Strings.openPuzzle));

  /// Back to the top after taps further down.
  Future<void> top(WidgetTester tester) async {
    await tester.drag(
      find.byType(SingleChildScrollView).last,
      const Offset(0, 4000),
    );
    await tester.pumpAndSettle();
  }

  Future<void> evidence(WidgetTester tester, Game game, String id) async {
    final card = find.widgetWithText(
      EvidenceCard,
      game.text(game.bundle.scenario.evidence[id]!.titleKey),
    );
    await tester.scrollUntilVisible(
      card,
      100,
      scrollable: find
          .descendant(
            of: find.byType(ListView),
            matching: find.byType(Scrollable),
          )
          .first,
    );
    await tapAndSettle(tester, card);
  }

  testWidgets('evidence', (tester) async {
    final game = await at(tester, 'pz_accusation', 320);
    await tapAndSettle(tester, find.text(Strings.navEvidence));
    await golden('evidence_320');
    await evidence(tester, game, 'ev_kiumars_receipt');
    await loadPictures(tester);
    await golden('evidence_document_320');
  });

  testWidgets('evidence, a photo placeholder', (tester) async {
    final game = await at(tester, 'pz_accusation', 480, height: 640);
    await tapAndSettle(tester, find.text(Strings.navEvidence));
    await evidence(tester, game, 'ev_photo_after');
    await loadPictures(tester);
    await golden('evidence_photo_480');
  });

  testWidgets('a picture full screen', (tester) async {
    final game = await at(tester, 'pz_accusation', 360, height: 640);
    await tapAndSettle(tester, find.text(Strings.navEvidence));
    await evidence(tester, game, 'ev_photo_before');
    await tapAndSettle(tester, find.text(Strings.enlarge));
    await loadPictures(tester);
    await golden('picture_full_360');
  });

  testWidgets('a picture in a chat, opened by a tap', (tester) async {
    setScreen(tester, 320, textScale: 1.3);
    reduceMotion(tester);
    final game = Game(bundle: await bundledCase(tester));
    final picture = find.byType(ImageContent);
    await game.save(
      playUntil(
        Playthrough.start(game.bundle.engine),
        (g) => g.history.any(
          (step) => step.events.any(
            (e) => e is MessageShown && e.assetId == 'img_tile',
          ),
        ),
      ),
    );
    await game.openCase(tester);
    await game.openThread(
      tester,
      (game.bundle.scenario.nodes.values.firstWhere(
        (n) => n is MessageNode && n.asset == 'img_tile',
      ) as MessageNode).thread,
    );
    await tester.scrollUntilVisible(
      picture,
      -100,
      scrollable: find
          .descendant(of: chatScreen, matching: find.byType(Scrollable))
          .first,
    );
    // The list only estimates what it has not laid out: move to the picture.
    await tester.ensureVisible(picture);
    await tester.pumpAndSettle();
    await tester.drag(
      find.descendant(of: chatScreen, matching: find.byType(Scrollable)).first,
      Offset(0, 120 - tester.getTopLeft(picture).dy),
    );
    await tester.pumpAndSettle();
    await loadPictures(tester);
    await golden('chat_picture_320_130');
    await tester.tapAt(tester.getTopLeft(picture) + const Offset(60, 100));
    await tester.pumpAndSettle();
    expect(find.byType(PictureScreen), findsOneWidget);
  });

  for (final width in [320.0, 480.0]) {
    testWidgets('notebook at $width', (tester) async {
      await at(tester, 'pz_accusation', width);
      final name = width.round();
      await tapAndSettle(tester, find.text(Strings.navNotebook));
      await golden('notebook_$name');
      await tester.drag(find.byType(ListView), const Offset(0, -4000));
      await tester.pumpAndSettle();
      await golden('notebook_conclusions_$name');
      await tapAndSettle(tester, find.text(Strings.tabTimeline));
      await golden('timeline_$name');
      await tapAndSettle(tester, find.text(Strings.tabPeople));
      await golden('people_$name');
    });
  }

  testWidgets('timeline and people, large text', (tester) async {
    await at(tester, 'pz_accusation', 320, textScale: 1.3);
    await tapAndSettle(tester, find.text(Strings.navNotebook));
    await tapAndSettle(tester, find.text(Strings.tabTimeline));
    await golden('timeline_320_130');
  });

  testWidgets('code, wrong, with a hint', (tester) async {
    final game = await at(tester, 'pz_lock_code', 320, textScale: 1.3);
    await puzzle(tester);
    await tapAndSettle(tester, find.text(Strings.showHint(1, 3)));
    await enterAnswer(tester, game, currentPuzzle(game), right: false);
    await tapAndSettle(tester, submitButton);
    FocusManager.instance.primaryFocus?.unfocus();
    await top(tester);
    await golden('puzzle_code_320_130');
  });

  testWidgets('order', (tester) async {
    await at(tester, 'pz_timeline', 320, height: 900);
    await puzzle(tester);
    await golden('puzzle_order_320');
  });

  testWidgets('contradiction, solved', (tester) async {
    final game = await at(tester, 'pz_alibi', 480, height: 900);
    await puzzle(tester);
    await enterAnswer(tester, game, currentPuzzle(game), right: true);
    await top(tester);
    await golden('puzzle_contradiction_480');
    await tapAndSettle(tester, submitButton);
    await golden('puzzle_solved_480');
  });

  testWidgets('compare', (tester) async {
    await at(tester, 'pz_compare', 320, height: 1500);
    await puzzle(tester);
    await loadPictures(tester);
    await golden('puzzle_compare_320');
  });

  testWidgets('accusation and its confirmation', (tester) async {
    final game = await at(tester, 'pz_accusation', 480, height: 1100);
    await puzzle(tester);
    await enterAnswer(tester, game, currentPuzzle(game), right: true);
    await top(tester);
    await golden('puzzle_accusation_480');
    await tapAndSettle(tester, submitButton);
    await golden('accusation_confirm_480');
  });
}
