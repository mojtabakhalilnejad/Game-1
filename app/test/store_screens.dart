/// PREVIEW screenshots for the store page (docs/store/listing.fa.md), at its
/// stopping points. No `_test` suffix, so the normal suite does not run it:
///
///     flutter test --update-goldens test/store_screens.dart
///     node ../docs/store/art/compose_screens.js
library;

import 'package:detective_engine/detective_engine.dart';
import 'package:flutter/gestures.dart' show kTouchSlop;
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/play/call_screen.dart';
import 'package:game_app/ui/session/projection.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'case_support.dart';
import 'play_support.dart';
import 'support.dart';

void main() {
  setUpAll(loadFonts);

  /// A 360 x 640 dp phone at ratio 3: 1080 x 1920.
  Future<Game> phone(WidgetTester tester) async {
    tester.view.devicePixelRatio = 3;
    tester.view.physicalSize = const Size(1080, 1920);
    addTearDown(tester.view.reset);
    reduceMotion(tester);
    return Game(bundle: await bundledCase(tester));
  }

  /// Tests draw shadows as black outlines unless told otherwise.
  void screen(String name, Future<void> Function(WidgetTester) body) {
    testWidgets(name, (tester) async {
      debugDisableShadows = false;
      try {
        await body(tester);
        await loadPictures(tester);
        expect(find.text(Strings.imageUnavailable), findsNothing);
        await expectLater(
          find.byType(MaterialApp),
          matchesGoldenFile('../../docs/store/art/screens/plain-$name.png'),
        );
      } finally {
        debugDisableShadows = true;
      }
    });
  }

  Playthrough until(Game game, bool Function(Playthrough) done) =>
      playUntil(Playthrough.start(game.bundle.engine), done);

  /// The second question, once the call is over.
  bool afterCall(Playthrough g) =>
      interactionOf(g) is AwaitChoice &&
      g.state.evidence.contains('ev_empty_frame');

  /// The chat, scrolled so the newest picture is whole on screen.
  Future<void> chat(WidgetTester tester, Game game) async {
    await game.openCase(tester);
    await game.openThread(tester, 'th_taraneh');
    await loadPictures(tester);
    await tester.pumpAndSettle();
    final list = find.byKey(const Key('chat-lines'));
    final picture = find.byType(Image).last;
    final above =
        tester.getTopLeft(list).dy + 8 - tester.getTopLeft(picture).dy;
    if (above > 0) {
      // Past the drag slop, which is not part of the scroll.
      await tester.drag(list, Offset(0, above + kTouchSlop));
      await tester.pumpAndSettle();
    }
  }

  screen('1-chat-painting', (tester) async {
    final game = await phone(tester);
    await game.save(until(game, (g) => interactionOf(g) is AwaitChoice));
    await chat(tester, game);
  });

  screen('2-chat-empty-frame', (tester) async {
    final game = await phone(tester);
    await game.save(until(game, afterCall));
    await chat(tester, game);
  });

  screen('3-evidence', (tester) async {
    final game = await phone(tester);
    final playthrough = until(game, afterCall);
    // Nothing but the two pieces the listing allows.
    expect(playthrough.state.evidence, {'ev_painting_wall', 'ev_empty_frame'});
    await game.save(playthrough);
    await chat(tester, game);
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await tester.tap(find.text(Strings.navEvidence));
    await tester.pumpAndSettle();
  });

  screen('4-call', (tester) async {
    final game = await phone(tester);
    await game.save(until(game, (g) => interactionOf(g) is AwaitCall));
    await game.openCase(tester);
    expect(find.byType(CallScreen), findsOneWidget);
    expect(find.text(Strings.answerCall), findsOneWidget);
  });

  screen('5-report-guide', (tester) async {
    final game = await phone(tester);
    await game.start(tester);
    await tester.ensureVisible(find.text(Strings.help));
    await tester.pumpAndSettle();
    await tester.tap(find.text(Strings.help));
    await tester.pumpAndSettle();
    for (var i = 0; i < 2; i++) {
      await tester.tap(find.text(Strings.introNext));
      await tester.pumpAndSettle();
    }
    expect(find.text(Strings.reportCard), findsOneWidget);
  });
}
