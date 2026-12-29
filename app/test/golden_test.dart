import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/proof/sample_bubble.dart';
import 'package:game_app/proof/sample_messages.dart';
import 'package:game_app/ui/theme/theme.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

Widget app(Widget child) => MaterialApp(
  debugShowCheckedModeBanner: false,
  theme: buildInkTheme(),
  home: Directionality(
    textDirection: TextDirection.rtl,
    child: Scaffold(body: child),
  ),
);

void main() {
  setUpAll(loadFonts);

  testWidgets('Persian specimen', (tester) async {
    setScreen(tester, 420);
    const lines = [
      'می‌خواهم کتاب‌ها را بخوانم',
      'پ چ ژ گ ک ی',
      'پچ‌پچ، ژاله، گل، کیک، یکی',
      '۰۱۲۳۴۵۶۷۸۹',
      'ساعت ۱۴:۳۵ تاریخ ۱۴۰۵/۱۰/۰۸ است.',
      // A bare ISO date after Persian letters is reordered by the Unicode
      // bidi rules; an isolate (U+2066 ... U+2069) keeps it as written.
      'بدون جداساز: 2026-12-29',
      'ساعت 07:45 تاریخ \u20662026-12-29\u2069 است.',
      'گوشی Samsung با Android و Wi-Fi کار می‌کند.',
      'نشانی https://example.com/a?b=1 را ببین.',
    ];
    await tester.pumpWidget(
      app(
        ListView(
          padding: const EdgeInsets.all(16),
          children: [
            for (final line in lines)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Text(line, style: const TextStyle(fontSize: 22)),
              ),
            const Text(
              'متن Medium',
              style: TextStyle(fontSize: 22, fontWeight: FontWeight.w500),
            ),
            const Text(
              'متن Bold',
              style: TextStyle(fontSize: 22, fontWeight: FontWeight.w700),
            ),
          ],
        ),
      ),
    );
    await expectLater(
      find.byType(Scaffold),
      matchesGoldenFile('goldens/persian_specimen.png'),
    );
  });

  testWidgets('hyphenated numbers in bubbles', (tester) async {
    setScreen(tester, 360);
    const texts = [
      'تاریخ ۲ 2026-12-29',
      'تاریخ ۱۴۰۵-۱۰-۰۸ است.',
      'شماره 0912-345-6789 را بگیر.',
      'دمای -5 درجه، 5 - 3 و پیش-نویس',
      'Android 2026-12-29 آماده است.',
      'نشانی https://example.com/2026-12-29 را ببین.',
    ];
    await tester.pumpWidget(
      app(
        ListView(
          children: [
            for (final (i, text) in texts.indexed)
              SampleBubble(
                message: SampleMessage(
                  number: i,
                  text: text,
                  time: '۱۰:۰۰',
                  outgoing: false,
                ),
              ),
          ],
        ),
      ),
    );
    await expectLater(
      find.byType(Scaffold),
      matchesGoldenFile('goldens/bidi_bubbles.png'),
    );
  });

  testWidgets('chat bubbles', (tester) async {
    setScreen(tester, 360);
    final messages = generateMessages(10);
    await tester.pumpWidget(
      app(
        ListView(
          children: [
            for (final m in messages.skip(1)) SampleBubble(message: m),
          ],
        ),
      ),
    );
    await expectLater(
      find.byType(Scaffold),
      matchesGoldenFile('goldens/chat_bubbles.png'),
    );
  });
}
