/// The upgrade check: the save set of an earlier case version, tried against a
/// package. No story is written here.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/src/reachability.dart';
import 'package:game_app/ui/session/case_bundle.dart';
import 'package:game_app/ui/session/projection.dart';
import 'package:game_app/ui/strings.dart';

/// The case of [folder] once for each of its locales, the default one first.
List<CaseBundle> bundlesOf(String folder) {
  final caseJson = File('$folder/case.json').readAsStringSync();
  final info = parseScenario(caseJson).info;
  final files = {
    for (final file in Directory(
      folder,
    ).listSync(recursive: true).whereType<File>())
      file.path.substring(folder.length + 1),
  };
  return [
    for (final locale in {info.defaultLocale, ...info.locales})
      CaseBundle.parse(
        caseJson: caseJson,
        localeJson: File('$folder/locales/$locale.json').readAsStringSync(),
        files: files,
      ),
  ];
}

/// Everything wrong with the [saves] of case version [version] on the package
/// [bundles], as `version name: reason`.
List<String> checkSaves(
  List<CaseBundle> bundles,
  SaveCodec codec,
  String version,
  Map<String, List<int>> saves,
) {
  final problems = <String>[];
  for (final MapEntry(key: name, value: bytes) in saves.entries) {
    void fail(String reason) => problems.add('$version $name: $reason');
    try {
      _checkSave(bundles, codec, version, bytes, fail);
    } catch (error) {
      fail('$error');
    }
  }
  return problems;
}

void _checkSave(
  List<CaseBundle> bundles,
  SaveCodec codec,
  String version,
  List<int> bytes,
  void Function(String) fail,
) {
  final engine = bundles.first.engine;
  final scenario = engine.scenario;
  final old = jsonDecode(utf8.decode(bytes)) as Map<String, Object?>;
  if (old['case_version'] != version) {
    return fail('a save of version ${old['case_version']}');
  }
  final Playthrough loaded;
  switch (codec.restore(bytes, scenario)) {
    case RestoreRefused(:final problem, :final detail):
      return fail('refused, ${problem.name}: $detail');
    case Restored(:final playthrough):
      loaded = playthrough;
  }

  // Nothing is lost or reset. An update may add flags, at their initial
  // values, and threads that are open from the start.
  final before = old['state']! as Map<String, Object?>;
  final threads = before['threads']! as List<Object?>;
  final expected = {
    ...before,
    'case_version': scenario.info.version,
    'flags': {...scenario.flags, ...before['flags']! as Map<String, Object?>},
    'threads': [
      ...threads,
      for (final thread in scenario.threads.values)
        if (thread.initiallyUnlocked && !threads.contains(thread.id)) thread.id,
    ],
  };
  final after = loaded.state.toJson();
  for (final key in {...expected.keys, ...after.keys}) {
    // Maps compare by their sorted form, lists in order.
    if (_canonical(expected[key]) != _canonical(after[key])) {
      fail("'$key' changed from ${expected[key]} to ${after[key]}");
    }
  }
  // A save of format 1 has none, and gets none.
  if (loaded.runId != old['run_id']) {
    fail('the run id changed from ${old['run_id']} to ${loaded.runId}');
  }
  final steps = (old['journal']! as Map<String, Object?>)['steps'];
  if (jsonEncode(steps) != jsonEncode(loaded.journalJson()['steps'])) {
    fail('the history changed');
  }

  for (final bundle in bundles) {
    for (final missing in _unresolved(bundle, loaded)) {
      fail('$missing does not resolve');
    }
  }

  _saveAgain(codec, scenario, loaded, 'saved again', fail);
  final route = endingRoute(engine, loaded.state);
  if (route == null) return fail('no ending can be reached');
  var end = loaded;
  for (final action in route) {
    final turn = end.apply(action);
    if (turn.result.rejection case final rejection?) {
      return fail('playing on is refused: ${rejection.name}');
    }
    end = turn.playthrough;
  }
  if (scenario.nodes[end.state.nodeId] is! EndingNode) {
    return fail('playing on reaches no ending');
  }
  _saveAgain(codec, scenario, end, 'finished and saved again', fail);
}

String _canonical(Object? value) => jsonEncode(switch (value) {
  final Map<String, Object?> map => {
    for (final key in map.keys.toList()..sort()) key: map[key],
  },
  _ => value,
});

void _saveAgain(
  SaveCodec codec,
  Scenario scenario,
  Playthrough game,
  String when,
  void Function(String) fail,
) {
  switch (codec.restore(codec.encode(game), scenario)) {
    case RestoreRefused(:final problem, :final detail):
      fail('$when it is refused, ${problem.name}: $detail');
    case Restored(:final playthrough):
      if (playthrough.state != game.state ||
          jsonEncode(playthrough.journalJson()) !=
              jsonEncode(game.journalJson())) {
        fail('$when it restores differently');
      }
      if (playthrough.runId != game.runId) {
        fail('$when the run id is ${playthrough.runId}, not ${game.runId}');
      }
  }
}

/// The text keys and media that the screens would ask for, for the history and
/// state of [game], and that this package does not have.
Set<String> _unresolved(CaseBundle bundle, Playthrough game) {
  final scenario = bundle.scenario;
  final missing = <String>{};

  void text(String? key) {
    if (bundle.text(key) == Strings.textUnavailable) missing.add("text '$key'");
  }

  void media(String? id) {
    if (id == null) return;
    final media = bundle.media(id);
    final asset = scenario.assets[id];
    if (asset == null || asset.status != 'planned' && !media.available) {
      missing.add("media '$id'");
    } else {
      text(asset.altKey);
    }
  }

  T? known<T>(Map<String, T> items, String kind, String id) {
    if (items[id] == null) missing.add("$kind '$id'");
    return items[id];
  }

  void character(String id) {
    final found = known(scenario.characters, 'character', id);
    if (found == null) return;
    text(found.nameKey);
    text(found.roleKey);
    if (found.bioKey != null) text(found.bioKey);
    media(found.avatar);
  }

  void thread(String id) {
    final found = known(scenario.threads, 'thread', id);
    if (found != null) text(found.titleKey);
  }

  void chapter(String id) {
    final found = known(scenario.chapters, 'chapter', id);
    if (found == null) return;
    text(found.titleKey);
    text(found.goalKey);
  }

  void evidence(String id) {
    final found = known(scenario.evidence, 'evidence', id);
    if (found == null) return;
    text(found.titleKey);
    text(found.bodyKey);
    media(found.asset);
  }

  void timeline(String id) {
    final found = known(scenario.timeline, 'timeline entry', id);
    if (found == null) return;
    text(found.timeKey);
    text(found.textKey);
  }

  /// What the puzzle screen and the notebook show of a puzzle.
  void puzzle(String id) {
    final found = known(scenario.puzzles, 'puzzle', id);
    if (found == null) return;
    text(found.promptKey);
    final labels = switch (found) {
      CodePuzzle() => const <Labelled>[],
      OrderPuzzle(:final items) => items,
      ContradictionPuzzle(:final statementKey, :final character) => () {
        text(statementKey);
        known(scenario.characters, 'character', character);
        return const <Labelled>[];
      }(),
      ImageComparePuzzle(:final regions) => regions,
      AccusationPuzzle(:final fields) => [
        for (final field in fields) ...[
          Labelled(field.id, field.promptKey),
          ...field.options,
        ],
      ],
    };
    for (final label in labels) {
      text(label.labelKey);
    }
  }

  for (final view in projectThreads(scenario, game)) {
    thread(view.id);
    for (final item in view.items) {
      switch (item) {
        case MessageItem():
          text(item.textKey);
          media(item.assetId);
          character(item.senderId);
        case CallItem():
          text(item.transcriptKey);
          media(item.assetId);
          character(item.callerId);
        case ChapterItem():
          chapter(item.chapterId);
        case EvidenceItem():
          evidence(item.evidenceId);
      }
    }
  }
  // What the chat does not show: the history's other events, then the state.
  for (final step in game.history) {
    if (step.choiceTextKey case final key?) text(key);
    for (final event in step.events) {
      switch (event) {
        case MessageShown():
          text(event.textKey);
          media(event.assetId);
        case CallReceived():
          text(event.transcriptKey);
          media(event.assetId);
        case HintRevealed():
          puzzle(event.puzzleId);
          text(event.textKey);
        case PuzzleOpened(:final puzzleId) ||
            AnswerIncorrect(:final puzzleId) ||
            PuzzleSolved(:final puzzleId):
          puzzle(puzzleId);
        case EvidenceAdded():
          evidence(event.evidenceId);
        case TimelineRevealed():
          timeline(event.entryId);
        case ThreadUnlocked():
          thread(event.threadId);
        case ChapterEntered():
          chapter(event.chapterId);
        case ChoiceOffered():
          thread(event.threadId);
        case EndingReached():
          final ending = known(scenario.endings, 'ending', event.endingId);
          if (ending != null) {
            text(ending.titleKey);
            text(ending.textKey);
          }
      }
    }
  }
  game.state.evidence.forEach(evidence);
  game.state.timeline.forEach(timeline);
  game.state.solvedPuzzles.forEach(puzzle);
  chapter(game.state.chapterId);
  return missing;
}
