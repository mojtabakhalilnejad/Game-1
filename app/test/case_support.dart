import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:game_app/ui/session/case_bundle.dart';

/// Case 1 from disk. Tests may know the case; app code may not.
const caseDir = '../scenarios/nilan-folio';

String caseJson() => File('$caseDir/case.json').readAsStringSync();

/// Case 1 as an update would ship it: the same package, a later patch version.
String newerCaseJson() {
  final json = caseJson();
  final [major, minor, patch] = caseBundle(json).scenario.info.version
      .split('.')
      .map(int.parse)
      .toList();
  final newer = json.replaceFirst(
    '"version": "$major.$minor.$patch"',
    '"version": "$major.$minor.${patch + 1}"',
  );
  if (newer == json) throw StateError('the version was not replaced');
  return newer;
}

CaseBundle caseBundle([String? json]) => CaseBundle.parse(
  caseJson: json ?? caseJson(),
  localeJson: File('$caseDir/locales/fa.json').readAsStringSync(),
);

Directory tempDirectory() {
  final directory = Directory.systemTemp.createTempSync('game_app_test');
  return directory;
}

/// The next action on the way to an ending: a hint first on every puzzle, then
/// the right answer; on a choice the first open option.
GameAction nextAction(Playthrough game) {
  final scenario = game.engine.scenario;
  final state = game.state;
  switch (scenario.nodes[state.nodeId]!) {
    case MessageNode() || CallNode():
      return const Continue();
    case ChoiceNode():
      return ChooseOption(game.engine.availableOptions(state).first.id);
    case PuzzleNode(:final puzzle):
      final p = scenario.puzzles[puzzle]!;
      if (!state.hintsUsed.containsKey(puzzle)) return const RequestHint();
      return switch (p) {
        CodePuzzle() => SubmitCode(p.solutions.first),
        OrderPuzzle() => SubmitOrder(p.solution),
        ContradictionPuzzle() => SubmitEvidence(p.solution),
        ImageComparePuzzle() => SubmitRegion(p.solution),
        AccusationPuzzle() => SubmitAccusation({
          for (final field in p.fields) field.id: field.solution,
        }),
      };
    case EndingNode() || BranchNode():
      throw StateError('nothing to do');
  }
}

/// Plays on until [done].
Playthrough playUntil(Playthrough game, bool Function(Playthrough) done) {
  var current = game;
  while (!done(current)) {
    final turn = current.apply(nextAction(current));
    if (turn.result.rejection != null) throw StateError('refused');
    current = turn.playthrough;
  }
  return current;
}

bool atPuzzle(Playthrough game) =>
    game.engine.scenario.nodes[game.state.nodeId] is PuzzleNode;

/// Wrong code answers until the playthrough holds [actions] actions.
Playthrough fillHistory(Playthrough game, int actions) {
  var current = playUntil(game, atPuzzle);
  while (current.state.actionCount < actions) {
    current = current.apply(const SubmitCode('0')).playthrough;
  }
  return current;
}

/// Writes and renames can be made to fail, as on a full disk.
class FailingFileSystem extends SaveFileSystem {
  bool failing = false;

  @override
  Future<void> writeFlushed(String path, List<int> bytes) {
    if (failing) {
      throw FileSystemException('no space left (test)', path);
    }
    return super.writeFlushed(path, bytes);
  }

  @override
  Future<void> rename(String from, String to) {
    if (failing) throw FileSystemException('read only (test)', from);
    return super.rename(from, to);
  }
}

/// Finished, with some of each: wrong answers on the first puzzle and only one
/// field of the report right.
Playthrough partialGame(CaseBundle bundle, {String? runId}) {
  var game = playUntil(
    Playthrough.start(bundle.engine, runId: runId),
    atPuzzle,
  );
  for (var i = 0; i < 2; i++) {
    game = game.apply(const SubmitCode('0')).playthrough;
  }
  final puzzles = bundle.scenario.puzzles;
  AccusationPuzzle? accusationAt(Playthrough g) =>
      switch (bundle.scenario.nodes[g.state.nodeId]) {
        PuzzleNode(:final puzzle) => switch (puzzles[puzzle]) {
          final AccusationPuzzle p => p,
          _ => null,
        },
        _ => null,
      };
  game = playUntil(game, (g) => accusationAt(g) != null);
  final fields = accusationAt(game)!.fields;
  game = game
      .apply(
        SubmitAccusation({
          for (final (i, field) in fields.indexed)
            field.id: i == 0
                ? field.solution
                : field.options.firstWhere((o) => o.id != field.solution).id,
        }),
      )
      .playthrough;
  return playUntil(
    game,
    (g) => bundle.scenario.nodes[g.state.nodeId] is EndingNode,
  );
}
