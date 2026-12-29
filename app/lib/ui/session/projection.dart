/// What the screens show, worked out from a playthrough. Pure.
///
/// Ids and text keys only; texts come from `CaseBundle`. An id that the package
/// no longer has is passed on as it is.
library;

import 'package:detective_engine/detective_engine.dart';

// ------------------------------------------------------------------- threads

sealed class ChatItem {
  const ChatItem(this.step);

  /// Index in the history of the step that showed it.
  final int step;
}

/// A message, or the option the player chose ([outgoing]).
final class MessageItem extends ChatItem {
  const MessageItem(
    super.step, {
    required this.senderId,
    required this.outgoing,
    required this.textKey,
    this.assetId,
  });
  final String senderId;
  final bool outgoing;
  final String textKey;
  final String? assetId;

  @override
  String toString() =>
      'message $step $senderId $outgoing $textKey ${assetId ?? ''}';
}

final class CallItem extends ChatItem {
  const CallItem(
    super.step, {
    required this.callerId,
    required this.transcriptKey,
    this.assetId,
  });
  final String callerId;
  final String transcriptKey;
  final String? assetId;

  @override
  String toString() => 'call $step $callerId $transcriptKey ${assetId ?? ''}';
}

/// Divider: a chapter began.
final class ChapterItem extends ChatItem {
  const ChapterItem(super.step, this.chapterId);
  final String chapterId;

  @override
  String toString() => 'chapter $step $chapterId';
}

/// System line: a clue was found.
final class EvidenceItem extends ChatItem {
  const EvidenceItem(super.step, this.evidenceId);
  final String evidenceId;

  @override
  String toString() => 'evidence $step $evidenceId';
}

class ThreadView {
  ThreadView({
    required this.id,
    required this.items,
    required this.unlocked,
    required this.unread,
  });

  final String id;

  /// Oldest first.
  final List<ChatItem> items;
  final bool unlocked;

  /// Incoming messages and calls not seen yet.
  final int unread;

  /// The newest message or call, for the list row. Null if there is none.
  ChatItem? get last =>
      items.where((i) => i is MessageItem || i is CallItem).lastOrNull;

  @override
  String toString() => '$id $unlocked $items';
}

/// Every unlocked thread and every thread with history, most recently active
/// first, then the empty ones in the case's order.
///
/// [seen] is the last step seen per thread, [seenThrough] that of the others.
///
/// A call has no thread in the schema: it is shown in the caller's thread (the
/// one with the fewest characters, if several), else in the last active one.
/// Chapter and clue lines go before the next message or call of their step,
/// else in the last active thread.
List<ThreadView> projectThreads(
  Scenario scenario,
  Playthrough game, {
  Map<String, int> seen = const {},
  int seenThrough = -1,
}) {
  final player =
      scenario.characters.values.where((c) => c.isPlayer).firstOrNull?.id ?? '';
  final threads = <String, List<ChatItem>>{};
  final choiceThreads = <String, String>{};
  var active = game.state.unlockedThreads.firstOrNull ?? '';
  final waiting = <ChatItem>[];

  void add(String thread, ChatItem item) {
    active = thread;
    (threads[thread] ??= [])
      ..addAll(waiting)
      ..add(item);
    waiting.clear();
  }

  for (final (step, entry) in game.history.indexed) {
    if (entry.choiceTextKey case final textKey?) {
      final node = entry.nodeId!;
      add(
        choiceThreads[node] ?? active,
        MessageItem(step, senderId: player, outgoing: true, textKey: textKey),
      );
    }
    for (final event in entry.events) {
      switch (event) {
        case MessageShown():
          add(
            event.threadId,
            MessageItem(
              step,
              senderId: event.from,
              outgoing: event.from == player,
              textKey: event.textKey,
              assetId: event.assetId,
            ),
          );
        case CallReceived():
          add(
            callThread(scenario, event.from) ?? active,
            CallItem(
              step,
              callerId: event.from,
              transcriptKey: event.transcriptKey,
              assetId: event.assetId,
            ),
          );
        case ChoiceOffered():
          choiceThreads[event.nodeId] = event.threadId;
        case ChapterEntered():
          waiting.add(ChapterItem(step, event.chapterId));
        case EvidenceAdded():
          waiting.add(EvidenceItem(step, event.evidenceId));
        // Puzzles, hints, timeline, unlocks and the ending have no chat line.
        case PuzzleOpened() ||
            HintRevealed() ||
            AnswerIncorrect() ||
            PuzzleSolved() ||
            TimelineRevealed() ||
            ThreadUnlocked() ||
            EndingReached():
          break;
      }
    }
    if (waiting.isNotEmpty) {
      (threads[active] ??= []).addAll(waiting);
      waiting.clear();
    }
  }

  final order = scenario.threads.keys.toList();
  final ids = {...game.state.unlockedThreads, ...threads.keys}.toList()
    ..sort((a, b) {
      final newest = (threads[b]?.last.step ?? -1).compareTo(
        threads[a]?.last.step ?? -1,
      );
      return newest != 0 ? newest : order.indexOf(a) - order.indexOf(b);
    });
  return [
    for (final id in ids)
      ThreadView(
        id: id,
        items: List.unmodifiable(threads[id] ?? const <ChatItem>[]),
        unlocked: game.state.unlockedThreads.contains(id),
        unread: (threads[id] ?? const <ChatItem>[])
            .where(
              (i) =>
                  i.step > (seen[id] ?? seenThrough) &&
                  (i is CallItem || (i is MessageItem && !i.outgoing)),
            )
            .length,
      ),
  ];
}

/// Where a call of [callerId] is shown; null if no thread has that character.
String? callThread(Scenario scenario, String callerId) {
  ChatThread? best;
  for (final thread in scenario.threads.values) {
    if (thread.characters.contains(callerId) &&
        (best == null || thread.characters.length < best.characters.length)) {
      best = thread;
    }
  }
  return best?.id;
}

// --------------------------------------------------------------- interaction

/// What the player can do now.
sealed class Interaction {
  const Interaction();
}

/// Apply `Continue` to move on.
final class AwaitContinue extends Interaction {
  const AwaitContinue(this.threadId);
  final String threadId;
}

/// A call to show; apply `Continue` when it is over.
final class AwaitCall extends Interaction {
  const AwaitCall({
    required this.callerId,
    required this.transcriptKey,
    this.assetId,
    this.threadId,
  });
  final String callerId;
  final String transcriptKey;
  final String? assetId;
  final String? threadId;
}

/// Apply `ChooseOption` with one of [options].
final class AwaitChoice extends Interaction {
  const AwaitChoice(this.threadId, this.options);
  final String threadId;
  final List<ChoiceOption> options;
}

/// See `Engine.availableEvidence` and `Engine.revealedHints` for what to show.
final class AwaitPuzzle extends Interaction {
  const AwaitPuzzle(this.puzzle);
  final Puzzle puzzle;
}

final class StoryOver extends Interaction {
  const StoryOver(this.endingId);
  final String endingId;
}

/// [game] must be one the engine accepts, as every started or loaded one is.
Interaction interactionOf(Playthrough game) {
  final scenario = game.engine.scenario;
  return switch (scenario.nodes[game.state.nodeId]) {
    MessageNode(:final thread) => AwaitContinue(thread),
    CallNode(:final from, :final transcriptKey, :final asset) => AwaitCall(
      callerId: from,
      transcriptKey: transcriptKey,
      assetId: asset,
      threadId: callThread(scenario, from),
    ),
    ChoiceNode(:final thread) => AwaitChoice(
      thread,
      game.engine.availableOptions(game.state),
    ),
    PuzzleNode(:final puzzle) => AwaitPuzzle(scenario.puzzles[puzzle]!),
    EndingNode(:final ending) => StoryOver(ending),
    BranchNode() || null => throw StateError('not a play state'),
  };
}
