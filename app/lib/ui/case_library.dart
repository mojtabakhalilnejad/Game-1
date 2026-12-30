/// The bundled cases and their one save directory.
library;

import 'package:detective_engine/save_files.dart';
import 'package:flutter/services.dart';

import 'session/case_bundle.dart';
import 'session/game_session.dart';
import 'session/player_profile.dart';
import 'session/save_directory.dart';

typedef LibraryLoader = Future<List<GameSession>> Function();

/// A session for every bundled case, not yet opened. They share one
/// [SaveFiles] and one [PlayerProfile]. Throws if the cases or the save folder
/// cannot be had.
Future<List<GameSession>> loadLibrary() async {
  final bundles = await CaseBundle.loadAll(rootBundle);
  final directory = await saveDirectory();
  if (directory == null) throw StateError('no save directory');
  final saves = SaveFiles(directory);
  final profile = PlayerProfile(saves);
  // Before any run starts: a damaged profile is recovered now, and closes the
  // runs saved until here (ADR 0003). It never throws.
  await profile.read();
  return [
    for (final bundle in bundles) GameSession(bundle, saves, profile: profile),
  ];
}
