import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/proof/gallery.dart';
import 'package:game_app/ui/game_app.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

const sections = ['chat', 'investigation', 'notices'];

List<Widget> samples(String section, TextEditingController code) =>
    switch (section) {
      'chat' => chatSamples(),
      'investigation' => investigationSamples(code),
      _ => noticeSamples(),
    };

/// Puts one gallery section on a screen exactly as tall as it needs.
Future<void> pumpSection(
  WidgetTester tester,
  String section, {
  required double width,
  double textScale = 1,
  String typed = '۱۴',
}) async {
  setScreen(tester, width, textScale: textScale, height: 6000);
  final code = TextEditingController(text: typed);
  addTearDown(code.dispose);
  await tester.pumpWidget(
    GameApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: Column(
            key: const Key('gallery'),
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: samples(section, code),
          ),
        ),
      ),
    ),
  );
  await tester.runAsync(
    () => precacheImage(samplePicture, tester.element(find.byType(Scaffold))),
  );
  // A fixed moment, so the spinner shows an arc and not a dot.
  await tester.pump(const Duration(milliseconds: 500));
  final height = tester.getSize(find.byKey(const Key('gallery'))).height;
  tester.view.physicalSize = Size(width, height.ceilToDouble());
  await tester.pump();
}

void main() {
  setUpAll(loadFonts);

  for (final section in sections) {
    for (final width in [320.0, 480.0]) {
      for (final scale in [1.0, 1.3]) {
        final name = '${section}_${width.round()}_${(scale * 100).round()}';
        testWidgets('golden $name', (tester) async {
          await pumpSection(tester, section, width: width, textScale: scale);
          expect(tester.takeException(), isNull);
          await expectLater(
            find.byType(Scaffold),
            matchesGoldenFile('goldens/gallery/$name.png'),
          );
        });
      }
    }

    testWidgets('$section does not overflow at 320 dp and 200% text', (
      tester,
    ) async {
      await pumpSection(tester, section, width: 320, textScale: 2);
      expect(tester.takeException(), isNull);
    });

    testWidgets('$section meets the accessibility guidelines', (tester) async {
      final semantics = tester.ensureSemantics();
      // The code field stays empty here: the contrast check samples a whole
      // text box, and two digits in a full-width field are mostly ground.
      // Merged nodes are skipped by the check; theme_test covers the colours.
      await pumpSection(tester, section, width: 360, typed: '');
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      // At 1x, small Persian digits are nearly all antialiasing, which the
      // check reads as their colour. Larger text has the same colours.
      await pumpSection(tester, section, width: 480, textScale: 2, typed: '');
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      semantics.dispose();
    });
  }
}
