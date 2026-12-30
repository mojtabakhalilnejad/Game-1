import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/main.dart';
import 'package:game_app/ui/components/chat_list_row.dart';
import 'package:game_app/ui/play/case_screen.dart';
import 'package:game_app/ui/play/chat_screen.dart';
import 'package:game_app/ui/play/intro_screen.dart';
import 'package:game_app/ui/session/case_bundle.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/session/player_profile.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'case_support.dart';
import 'support.dart';

/// The save jobs on the spot: a widget test's faked clock never gets the answer
/// of a worker isolate. `session_test.dart` and one test of `play_test.dart`
/// keep the real worker.
Future<R> runHere<R>(R Function() job) async => job();

/// Saves in memory: real disk futures do not finish in a widget test.
class MemoryFileSystem extends SaveFileSystem {
  final Map<String, List<int>> saved = {};
  bool failing = false;

  @override
  Future<List<int>?> read(String path) async => saved[path];
  @override
  Future<bool> exists(String path) async => saved.containsKey(path);
  @override
  Future<void> createDirectory(String path) async {}
  @override
  Future<void> writeFlushed(String path, List<int> bytes) async {
    if (failing) throw FileSystemException('full (test)', path);
    saved[path] = bytes;
  }

  @override
  Future<void> rename(String from, String to) async {
    if (failing) throw FileSystemException('read only (test)', from);
    saved[to] = saved.remove(from)!;
  }

  @override
  Future<void> delete(String path) async => saved.remove(path);

  @override
  Future<List<String>> list(String path) async => {
    for (final file in saved.keys)
      if (file.startsWith('$path/'))
        '$path/${file.substring(path.length + 1).split('/').first}',
  }.toList();
}

/// The phone's clock in these tests: noon, the same day in every time zone near.
const testNow = '2026-12-30T12:00:00.000Z';

/// Case 1 read from disk, played through the whole app.
class Game {
  /// [saveDirectory] gives the app's own saves instead: the real disk and the
  /// real worker. Waiting for those takes `tester.runAsync`.
  Game({
    MemoryFileSystem? files,
    CaseBundle? bundle,
    this.saveDirectory,
    this.worker = runHere,
  }) : files = files ?? MemoryFileSystem(),
       bundle = bundle ?? caseBundle();

  final String? saveDirectory;

  /// For saves in memory.
  final SaveWorker worker;

  final MemoryFileSystem files;
  final CaseBundle bundle;
  late GameSession session;
  late PlayerProfile profile;

  String path(String name) => 'root/${bundle.scenario.info.id}/$name';

  SaveFiles _saves() => switch (saveDirectory) {
    final directory? => SaveFiles(directory),
    null => SaveFiles('root', files: files, worker: worker),
  };

  String text(String? key) => bundle.text(key);
  String get title => text(bundle.scenario.info.titleKey);

  /// Writes a save before the app starts.
  Future<void> save(Playthrough game) async {
    await _saves().save(bundle.scenario, game);
  }

  Widget app() {
    final saves = _saves();
    return MainApp(
      // A new key: the app starts again, as after being closed.
      key: UniqueKey(),
      developerTools: false,
      platform: const FakePlatform(),
      load: () async => [
        session = GameSession(
          bundle,
          saves,
          profile: profile = PlayerProfile(saves, now: () => testNow),
        ),
      ],
    );
  }

  Future<void> start(WidgetTester tester) async {
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
  }

  /// Home, then the case, past the introduction if it is the first time.
  Future<void> openCase(WidgetTester tester) async {
    await start(tester);
    await tester.ensureVisible(find.byType(FilledButton).first);
    await tester.pumpAndSettle();
    await tester.tap(find.byType(FilledButton).first);
    await tester.pumpAndSettle();
    await skipIntro(tester);
  }

  Future<void> openThread(WidgetTester tester, String threadId) async {
    await tester.tap(
      find.widgetWithText(ChatListRow, bundle.threadTitle(threadId)),
    );
    await tester.pumpAndSettle();
  }
}

Future<void> skipIntro(WidgetTester tester) async {
  if (find.byType(IntroScreen).evaluate().isEmpty) return;
  await tester.tap(find.text(Strings.introSkip));
  await tester.pumpAndSettle();
}

/// The case as the app ships it, with its pictures. Those on screen still need
/// `loadPictures`.
Future<CaseBundle> bundledCase(WidgetTester tester) async =>
    (await tester.runAsync(() => CaseBundle.loadAll(rootBundle)))!.single;

void reduceMotion(WidgetTester tester, {bool screenReader = false}) {
  tester.platformDispatcher.accessibilityFeaturesTestValue =
      FakeAccessibilityFeatures(
        disableAnimations: true,
        accessibleNavigation: screenReader,
      );
  addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
}

void lifecycle(WidgetTester tester, List<AppLifecycleState> states) {
  for (final state in states) {
    tester.binding.handleAppLifecycleStateChanged(state);
  }
}

void leaveApp(WidgetTester tester) => lifecycle(tester, [
  AppLifecycleState.inactive,
  AppLifecycleState.hidden,
  AppLifecycleState.paused,
]);

void returnToApp(WidgetTester tester) => lifecycle(tester, [
  AppLifecycleState.hidden,
  AppLifecycleState.inactive,
  AppLifecycleState.resumed,
]);

/// The `Text` widgets on screen.
Iterable<String> textsOnScreen(WidgetTester tester) => tester
    .widgetList<Text>(find.byType(Text))
    .map((t) => t.data ?? t.textSpan!.toPlainText());

final chatScreen = find.byType(ChatScreen);
final caseScreen = find.byType(CaseScreen);
