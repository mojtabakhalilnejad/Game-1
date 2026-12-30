import 'package:detective_engine/detective_engine.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/session/projection.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'case_support.dart';
import 'play_support.dart';
import 'support.dart';

/// The screens with case 1 text.
void main() {
  setUpAll(loadFonts);

  Future<void> golden(String name) => expectLater(
    find.byType(MaterialApp),
    matchesGoldenFile('goldens/screens/$name.png'),
  );

  Future<Game> restored(
    WidgetTester tester,
    double width,
    bool Function(Playthrough) done, {
    double textScale = 1,
    bool pictures = false,
  }) async {
    setScreen(tester, width, textScale: textScale);
    reduceMotion(tester);
    final game = Game(bundle: pictures ? await bundledCase(tester) : null);
    await game.save(playUntil(Playthrough.start(game.bundle.engine), done));
    return game;
  }

  for (final width in [320.0, 480.0]) {
    testWidgets('home and case at $width', (tester) async {
      final game = await restored(tester, width, atPuzzle);
      await game.start(tester);
      await golden('home_${width.round()}');
      await tester.tap(find.text(Strings.continueCase));
      await tester.pumpAndSettle();
      await golden('threads_${width.round()}');
    });

    testWidgets('a chat with replies at $width', (tester) async {
      final game = await restored(
        tester,
        width,
        (g) => g.history.length > 6 && interactionOf(g) is AwaitChoice,
        pictures: true,
      );
      await game.openCase(tester);
      await game.openThread(tester, game.session.threads.first.id);
      await loadPictures(tester);
      // The picture itself, not its stand-in.
      expect(find.byType(Image), findsWidgets);
      expect(find.text(Strings.imageUnavailable), findsNothing);
      await golden('chat_${width.round()}');
    });
  }

  testWidgets('a chat with a puzzle waiting, large text', (tester) async {
    final game = await restored(tester, 320, atPuzzle, textScale: 1.3);
    await game.openCase(tester);
    await game.openThread(tester, game.session.threads.first.id);
    await golden('chat_puzzle_320_130');
  });

  testWidgets('a new chat, typing', (tester) async {
    setScreen(tester, 320);
    final game = Game();
    await game.openCase(tester);
    await tester.tap(find.text(game.bundle.threadTitle('th_taraneh')));
    for (var i = 0; i < 9; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    await golden('chat_typing_320');
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a call, ringing and answered', (tester) async {
    final game = await restored(
      tester,
      320,
      (g) => interactionOf(g) is AwaitCall,
    );
    await game.openCase(tester);
    await golden('call_ringing_320');
    await tester.tap(find.text(Strings.answerCall));
    await tester.pumpAndSettle();
    await golden('call_transcript_320');
  });

  // Tall enough for the whole ending with its card.
  for (final (width, height) in [(320.0, 1900.0), (480.0, 1500.0)]) {
    testWidgets('an ending with its report card at $width', (tester) async {
      setScreen(tester, width, height: height);
      reduceMotion(tester);
      final game = Game();
      // At 480 a run that counts; at 320 one from before runs had an id.
      await game.save(
        partialGame(game.bundle, runId: width == 480 ? 'run-1' : null),
      );
      await game.openCase(tester);
      await golden('report_${width.round()}');
    });
  }

  for (final (width, textScale) in [(320.0, 1.3), (480.0, 1.0)]) {
    testWidgets('the introduction at $width', (tester) async {
      setScreen(tester, width, textScale: textScale, height: 640);
      final game = Game();
      await game.start(tester);
      await tester.ensureVisible(find.text(Strings.startCase));
      await tester.pumpAndSettle();
      await tester.tap(find.text(Strings.startCase));
      await tester.pumpAndSettle();
      for (var page = 1; page <= 3; page++) {
        await golden('intro${page}_${width.round()}');
        if (page < 3) {
          await tester.tap(find.text(Strings.introNext));
          await tester.pumpAndSettle();
        }
      }
    });
  }
}
