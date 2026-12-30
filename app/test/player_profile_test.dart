/// Recording from the play flow, on the real disk and worker.
library;

import 'dart:io';

import 'package:detective_engine/save_files.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/session/player_profile.dart';

import 'case_support.dart';

void main() {
  final bundle = caseBundle();
  late Directory root;

  setUp(() => root = tempDirectory());
  tearDown(() => root.deleteSync(recursive: true));

  File file(String name) => File('${root.path}/$name');

  Future<(GameSession, PlayerProfile)> open() async {
    final saves = SaveFiles(root.path);
    final profile = PlayerProfile(saves);
    final session = GameSession(bundle, saves, profile: profile);
    addTearDown(session.dispose);
    await session.open();
    return (session, profile);
  }

  Future<void> play(GameSession session, {int? actions}) async {
    var done = 0;
    while (session.state is SessionPlaying && done != actions) {
      final state = session.state as SessionPlaying;
      session.apply(nextAction(state.game), step: state.step);
      done++;
    }
    await session.saved;
  }

  test('ids are version 4 UUIDs and differ', () {
    final ids = {for (var i = 0; i < 100; i++) randomId()};
    expect(ids, hasLength(100));
    final form = RegExp(
      r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
    );
    expect(ids, everyElement(matches(form)));
  });

  test('the run id lasts from start to ending, which records it', () async {
    final (first, _) = await open();
    final id = first.state.game!.runId!;
    await play(first, actions: 5);
    final (session, profile) = await open();
    expect(session.state.game!.runId, id);
    expect((await profile.read()).results, isEmpty);
    await play(session);
    expect(session.state, isA<SessionEnded>());
    final view = await profile.read();
    expect(view.results.single.runId, id);
    expect(view.results.single.counted, isTrue);
    final record = profile.record(view);
    expect(record.total, view.results.single.total);
  });

  test('opening a finished save records what a kill left out', () async {
    final (session, _) = await open();
    await play(session);
    file('results.json').deleteSync();
    final (again, profile) = await open();
    await again.saved;
    expect((await profile.read()).results, hasLength(1));
  });

  test('start over gives a new run id', () async {
    final (session, _) = await open();
    await play(session, actions: 1);
    final id = session.state.game!.runId;
    expect(await session.startOver(), isTrue);
    expect(session.state.game!.runId, isNot(id));
  });

  test('deleting with a run in progress leaves it unrecorded', () async {
    final (session, profile) = await open();
    await profile.setNickname('name');
    await play(session, actions: 3);
    expect(await profile.delete(), isTrue);
    await play(session);
    final view = await profile.read();
    expect(view.nickname, isNull);
    expect(view.results, isEmpty);
    // The next run counts.
    await session.startOver();
    await play(session);
    expect((await profile.read()).results, hasLength(1));
  });

  test('a case nothing was done in still counts after deletion', () async {
    final (session, profile) = await open();
    expect(await profile.delete(), isTrue);
    await play(session);
    expect((await profile.read()).results, hasLength(1));
  });

  test('a nickname is counted by what the player sees', () async {
    final (_, profile) = await open();
    // One character of seven code points.
    const family = '\u{1F468}\u200D\u{1F469}\u200D\u{1F467}\u200D\u{1F466}';
    expect(await profile.setNickname(family * 24), NicknameResult.saved);
    expect(await profile.setNickname(family * 25), NicknameResult.invalid);
  });
}
