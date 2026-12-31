/// The bundled cases and their one save directory.
library;

import 'package:detective_engine/save_files.dart';
import 'package:flutter/services.dart';

import '../access/load_case_access.dart';
import 'session/case_bundle.dart';
import 'session/game_session.dart';
import 'session/player_profile.dart';
import 'session/save_directory.dart';

typedef LibraryLoader = Future<List<GameSession>> Function();

/// The store of the bundled cases' saves. `test/upgrade_saves_test.dart`
/// restores the saves of published versions with its codec, so a case migration
/// is registered here.
SaveFiles appSaves(String directory) => SaveFiles(directory);

/// A session for every bundled case, not yet opened. They share one
/// [SaveFiles], one [PlayerProfile] and one [CaseAccess]. Throws if the cases or the save folder
/// cannot be had.
Future<List<GameSession>> loadLibrary() async {
  final bundles = await CaseBundle.loadAll(rootBundle);
  final directory = await saveDirectory();
  if (directory == null) throw StateError('no save directory');
  final saves = appSaves(directory);
  final profile = PlayerProfile(saves);
  // Before any run starts: a damaged profile is recovered now, and closes the
  // runs saved until here (ADR 0003). It never throws.
  await profile.read();
  final access = await loadCaseAccess(
    saves: saves,
    caseIds: [for (final bundle in bundles) bundle.scenario.info.id],
  );
  return [
    for (final bundle in bundles)
      GameSession(bundle, saves, profile: profile, access: access),
  ];
}
