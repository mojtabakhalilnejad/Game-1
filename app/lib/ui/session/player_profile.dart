/// The local profile as the app uses it: ids, the phone's clock, and the
/// sessions whose runs it records.
library;

import 'dart:math';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:flutter/widgets.dart' show StringCharacters;

import 'game_session.dart';

/// A random UUID (version 4), for a run or a player. Not derived from anything.
String randomId() {
  final random = Random.secure();
  final bytes = List.generate(16, (_) => random.nextInt(256));
  bytes[6] = bytes[6] & 0x0f | 0x40;
  bytes[8] = bytes[8] & 0x3f | 0x80;
  final hex = [for (final b in bytes) b.toRadixString(16).padLeft(2, '0')]
      .join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
      '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}

/// One for the whole app; each [GameSession] made with it joins.
class PlayerProfile {
  PlayerProfile(SaveFiles saves, {String Function()? now})
    : files = ProfileFiles(
        saves,
        newId: randomId,
        now: now ?? () => DateTime.now().toUtc().toIso8601String(),
      );

  final ProfileFiles files;
  final Set<GameSession> _sessions = {};

  void attach(GameSession session) => _sessions.add(session);
  void detach(GameSession session) => _sessions.remove(session);

  /// Nickname, results, and whether something was lost.
  Future<ProfileView> read() => files.read();

  /// Best per case, total, average and history of what [read] gave.
  PersonalRecord record(ProfileView view) => PersonalRecord(view.results, {
    for (final session in _sessions)
      session.bundle.scenario.info.id: ?session.bundle.scenario.scoring?.sha256,
  });

  /// At most 24 characters as the player sees them; empty removes it.
  Future<NicknameResult> setNickname(String text) =>
      files.setNickname(text, (s) => s.characters.length);

  /// Removes profile, results and nickname. Saved games stay, and their runs
  /// are never recorded. Ask the player first.
  Future<bool> delete() async {
    await Future.wait([for (final session in _sessions) session.saved]);
    return files.delete(
      openRuns: [
        for (final session in _sessions)
          // A case nothing was done in starts its run later.
          if (session.state.game case final Playthrough game
              when game.state.actionCount > 0)
            ?game.runId,
      ],
    );
  }
}
