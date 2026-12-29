import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/main.dart';
import 'package:game_app/ui/components/cards.dart';
import 'package:game_app/ui/components/chat_list_row.dart';
import 'package:game_app/ui/components/chat_parts.dart';
import 'package:game_app/ui/components/message_bubble.dart';
import 'package:game_app/ui/components/notebook.dart';
import 'package:game_app/ui/components/notices.dart';
import 'package:game_app/ui/components/puzzle.dart';
import 'package:game_app/ui/components/states.dart';
import 'package:game_app/ui/content_text.dart';
import 'package:game_app/ui/display_text.dart';
import 'package:game_app/ui/game_app.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

Future<void> pump(
  WidgetTester tester,
  Widget child, {
  bool reduceMotion = false,
}) async {
  tester.platformDispatcher.accessibilityFeaturesTestValue =
      FakeAccessibilityFeatures(disableAnimations: reduceMotion);
  addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
  await tester.pumpWidget(
    GameApp(
      home: Scaffold(body: ListView(children: [child])),
    ),
  );
}

void main() {
  setUpAll(loadFonts);

  test('digits become Persian, from Latin and Arabic', () {
    expect(toPersianDigits('21:05 \u0663 ۷'), '۲۱:۰۵ ۳ ۷');
    expect(formatDuration(const Duration(seconds: 75)), '۱:۱۵');
  });

  testWidgets('a chat row is one button, read in order', (tester) async {
    final semantics = tester.ensureSemantics();
    var taps = 0;
    await pump(
      tester,
      ChatListRow(
        name: 'نگار',
        preview: 'سلام',
        time: '18:20',
        unread: 2,
        onTap: () => taps++,
      ),
    );
    final node = tester.getSemantics(find.byType(ChatListRow));
    expect(node.flagsCollection.isButton, isTrue);
    expect(node.label, 'نگار\n۱۸:۲۰\nسلام\n۲ پیام خوانده‌نشده');
    await tester.tap(find.byType(ChatListRow));
    expect(taps, 1);
    semantics.dispose();
  });

  testWidgets('bubbles sit on their side and say who speaks', (tester) async {
    final semantics = tester.ensureSemantics();
    await pump(
      tester,
      const Column(
        children: [
          MessageBubble(sender: 'نگار', time: '18:02', child: ContentText('آ')),
          MessageBubble(
            sender: '',
            time: '18:03',
            outgoing: true,
            child: ContentText('ب'),
          ),
        ],
      ),
    );
    final width = tester.getSize(find.byType(Scaffold)).width;
    expect(tester.getCenter(find.text('آ')).dx, greaterThan(width / 2));
    expect(tester.getCenter(find.text('ب')).dx, lessThan(width / 2));
    expect(find.bySemanticsLabel(RegExp('^نگار')), findsOneWidget);
    expect(find.bySemanticsLabel(RegExp('^${Strings.you}')), findsOneWidget);
    semantics.dispose();
  });

  testWidgets('English content keeps its order and the start edge', (
    tester,
  ) async {
    await pump(tester, const ContentText('Room B12.'));
    final text = tester.widget<Text>(find.byType(Text));
    expect(text.textDirection, TextDirection.ltr);
    expect(text.textAlign, TextAlign.right);
  });

  testWidgets('clue and conclusion differ in words and icon', (tester) async {
    final semantics = tester.ensureSemantics();
    await pump(
      tester,
      const Column(
        children: [
          NotebookEntry.clue(text: 'الف'),
          NotebookEntry.conclusion(text: 'ب'),
        ],
      ),
    );
    expect(find.bySemanticsLabel('${Strings.clue}\nالف'), findsOneWidget);
    expect(find.bySemanticsLabel('${Strings.conclusion}\nب'), findsOneWidget);
    expect(find.byIcon(Icons.push_pin), findsOneWidget);
    expect(find.byIcon(Icons.help_outline), findsOneWidget);
    semantics.dispose();
  });

  testWidgets('a picked evidence card says so', (tester) async {
    final semantics = tester.ensureSemantics();
    await pump(
      tester,
      EvidenceCard(
        title: 'الف',
        detail: 'ب',
        icon: Icons.photo,
        selected: true,
        onTap: () {},
      ),
    );
    final node = tester.getSemantics(find.byType(EvidenceCard));
    expect(node.flagsCollection.isSelected.toBoolOrNull(), isTrue);
    expect(node.label, contains(Strings.selected));
    semantics.dispose();
  });

  testWidgets('the code field shows Persian digits and drops nothing', (
    tester,
  ) async {
    final controller = TextEditingController();
    addTearDown(controller.dispose);
    await pump(tester, CodeInput(controller: controller));
    await tester.enterText(find.byType(TextField), '4a0\u06637');
    expect(controller.text, '۴a۰۳۷');
  });

  testWidgets('hints open one step at a time and then stop', (tester) async {
    final shown = <String>[];
    await pump(
      tester,
      StatefulBuilder(
        builder: (context, setState) => HintPanel(
          revealed: shown,
          onRequest: () => setState(() => shown.add('نکته')),
        ),
      ),
    );
    for (var step = 1; step <= 3; step++) {
      await tester.tap(find.text(Strings.showHint(step, 3)));
      await tester.pump();
      expect(find.text(Strings.hint(step)), findsOneWidget);
    }
    expect(find.text(Strings.allHintsShown), findsOneWidget);
    await tester.tap(find.text(Strings.allHintsShown));
    expect(shown, hasLength(3));
  });

  testWidgets('a history-full notice only acts on a written choice', (
    tester,
  ) async {
    var kept = 0;
    var restarted = 0;
    await pump(
      tester,
      Builder(
        builder: (context) => TextButton(
          onPressed: () => showDialog<void>(
            context: context,
            barrierDismissible: false,
            builder: (_) => NoticeDialog.historyFull(
              onKeepReading: () => kept++,
              onStartOver: () => restarted++,
            ),
          ),
          child: const Text('باز'),
        ),
      ),
    );
    await tester.tap(find.text('باز'));
    await tester.pumpAndSettle();
    await tester.tapAt(const Offset(2, 2));
    await tester.pumpAndSettle();
    expect(find.byType(NoticeDialog), findsOneWidget);
    expect((kept, restarted), (0, 0));
    await tester.tap(find.text(Strings.keepReading));
    expect((kept, restarted), (1, 0));
  });

  testWidgets('choices report which one was taken', (tester) async {
    int? chosen;
    await pump(
      tester,
      ChoiceButtons(options: const ['الف', 'ب'], onChosen: (i) => chosen = i),
    );
    await tester.tap(find.text('ب'));
    expect(chosen, 1);
  });

  testWidgets('reduced motion stops the typing dots and spinner', (
    tester,
  ) async {
    await pump(
      tester,
      const Column(
        children: [
          TypingIndicator(name: 'نگار'),
          LoadingState(),
        ],
      ),
      reduceMotion: true,
    );
    await tester.pumpAndSettle();
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(tester.hasRunningAnimations, isFalse);
  });

  testWidgets('with motion the typing dots move', (tester) async {
    await pump(tester, const TypingIndicator(name: 'نگار'));
    await tester.pump(const Duration(milliseconds: 500));
    expect(tester.hasRunningAnimations, isTrue);
  });

  testWidgets('Material says its own words in Persian', (tester) async {
    await pump(tester, const DocumentCard(title: 'الف'));
    final context = tester.element(find.byType(DocumentCard));
    expect(MaterialLocalizations.of(context).backButtonTooltip, Strings.back);
  });

  testWidgets('each bundled font registers its licence', (tester) async {
    registerFontLicenses();
    final licences = await tester.runAsync(() async {
      rootBundle.clear();
      return LicenseRegistry.licenses.toList();
    });
    final names = {for (final l in licences!) ...l.packages};
    expect(names, containsAll(['Vazirmatn', 'Lalezar', 'Gulzar']));
  });
}
