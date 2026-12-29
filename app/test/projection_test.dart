import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/session/projection.dart';

import 'case_support.dart';

void main() {
  final bundle = caseBundle();
  final scenario = bundle.scenario;
  final end = playUntil(
    Playthrough.start(bundle.engine),
    (g) => scenario.nodes[g.state.nodeId] is EndingNode,
  );
  final threads = projectThreads(scenario, end);
  final items = [for (final thread in threads) ...thread.items];

  test('every shown message, choice and call is in a thread, once', () {
    final events = [for (final step in end.history) ...step.events];
    final choices = end.history.where((s) => s.choiceTextKey != null);
    final messages = items.whereType<MessageItem>();
    expect(
      messages.length,
      events.whereType<MessageShown>().length + choices.length,
    );
    // Some messages of the case are the player's own.
    expect(
      messages.where((m) => m.outgoing).length,
      choices.length +
          events
              .whereType<MessageShown>()
              .where((e) => scenario.characters[e.from]!.isPlayer)
              .length,
    );
    expect(
      items.whereType<CallItem>().length,
      events.whereType<CallReceived>().length,
    );
    expect(
      items.whereType<EvidenceItem>().map((i) => i.evidenceId).toSet(),
      end.state.evidence.toSet(),
    );
    expect(items.whereType<ChapterItem>(), isNotEmpty);
  });

  test('a call is in the caller thread', () {
    for (final thread in threads) {
      for (final call in thread.items.whereType<CallItem>()) {
        expect(
          scenario.threads[thread.id]!.characters,
          contains(call.callerId),
        );
      }
    }
  });

  test('threads are unlocked ones, newest first, items in order', () {
    expect(threads.map((t) => t.id).toSet(), end.state.unlockedThreads.toSet());
    final newest = [for (final t in threads) t.last?.step ?? -1];
    expect(newest, [...newest]..sort((a, b) => b - a));
    for (final thread in threads) {
      final steps = [for (final item in thread.items) item.step];
      expect(steps, [...steps]..sort());
    }
  });

  test('unread counts incoming items after the last seen step', () {
    for (final thread in projectThreads(scenario, end)) {
      expect(
        thread.unread,
        thread.items
            .where((i) => i is CallItem || (i is MessageItem && !i.outgoing))
            .length,
      );
    }
    final restored = projectThreads(
      scenario,
      end,
      seenThrough: end.history.length - 1,
    );
    expect(restored.every((t) => t.unread == 0), isTrue);
  });

  test('a session marks a thread read', () async {
    final root = tempDirectory();
    addTearDown(() => root.deleteSync(recursive: true));
    final session = GameSession(bundle, SaveFiles(root.path));
    await session.open();
    final first = session.threads.first;
    expect(first.unread, 1);
    session.markRead(first.id);
    expect(session.threads.first.unread, 0);
    session.apply(const Continue(), step: 0);
    expect(session.threads.first.unread, 1);
    await session.saved;
  });

  test('ids unknown to the package do not break it', () {
    final other = parseScenario(
      caseJson().replaceAll('th_', 'xx_').replaceAll('"taraneh"', '"nobody"'),
    );
    expect(projectThreads(other, end), isNotEmpty);
  });
}
