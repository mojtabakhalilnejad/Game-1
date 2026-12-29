/// Restoring across versions: a save must still be able to reach an ending,
/// and engine versions are checked.
library;

import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:detective_engine/src/reachability.dart';
import 'package:test/test.dart';

import 'save_support.dart';
import 'support.dart';

typedef Package = Map<String, Object?>;

/// Version 1.1.0 of the fixture, in which `n_call` collects `ev_three`.
/// [needing] puzzles then require it, which earlier saves do not have.
Scenario update([void Function(Package)? edit]) => versioned('1.1.0', (p) {
  (entry(p, 'nodes', 'n_call')['effects']! as List<Object?>).add({
    'add_evidence': 'ev_three',
  });
  edit?.call(p);
});

void needImage(Package p) =>
    (entry(p, 'puzzles', 'pz_image')['evidence']! as List<Object?>).add(
      'ev_three',
    );

void needContra(Package p) =>
    entry(p, 'puzzles', 'pz_contra')['solution'] = 'ev_three';

void hideOptions(Package p) {
  for (final option
      in entry(p, 'nodes', 'n_hub')['options']! as List<Object?>) {
    (option! as Package)['when'] = {'has_evidence': 'ev_three'};
  }
}

/// Collects `ev_three`, which repairs the states [update] blocks.
CaseMigration repair({String to = '1.1.0', int from = 1}) => CaseMigration(
  caseId: 'fx_case',
  fromMajor: from,
  toVersion: to,
  migrate: (s) => {
    ...s,
    'evidence': {...s['evidence']! as List<Object?>, 'ev_three'}.toList(),
  },
);

/// A package in which only a counter reaching [target] leads to the end.
Scenario counting(int target, {int by = 1, bool blocked = false}) =>
    versioned('1.1.0', (p) {
      entry(p, 'nodes', 'n_hub')['options'] = [
        {
          'id': 'opt_count',
          'text_key': 't.opt',
          'next': 'n_hub',
          'effects': [
            {'add_to_flag': 'fx_count', 'by': by},
          ],
        },
        {
          'id': 'opt_done',
          'text_key': 't.opt',
          'next': 'n_end_good',
          'when': {
            'all': [
              {'flag': 'fx_count', 'op': 'gte', 'value': target},
              if (blocked) {'has_evidence': 'ev_three'},
            ],
          },
        },
      ];
    });

void main() {
  final engine = engineFor(basicPackage());
  late final atImage = played(engine, const [
    ...toHub,
    ChooseOption('opt_image'),
  ]);
  late final atHub = played(engine, toHub);

  group('a save that an update leaves without an ending is refused', () {
    void refused(Playthrough save, Scenario newer) {
      // The package itself can be finished.
      final fresh = Engine(newer);
      expect(searchEnding(fresh, fresh.start().state), EndingSearch.reachable);
      expectRefused(
        codec.restore(codec.encode(save), newer),
        SaveProblem.noEndingReachable,
      );
    }

    test('resting on a puzzle that now needs evidence', () {
      expect(atImage.state.evidence, isNot(contains('ev_three')));
      refused(atImage, update(needImage));
    });

    test('resting on a contradiction', () {
      refused(
        played(engine, const [...toHub, ChooseOption('opt_contra')]),
        update(needContra),
      );
    });

    test('resting on a choice whose options are all hidden', () {
      refused(atHub, update(hideOptions));
    });

    test('some steps before the block', () {
      refused(
        played(engine, const [Continue(), Continue()]),
        update(needImage),
      );
      refused(
        played(engine, const [...toHub, ChooseOption('opt_code')]),
        update(needImage),
      );
    });

    test('also across an engine version alone', () {
      final body = bodyOf(codec.encode(atHub))..['engine_version'] = '0.0.1';
      final package = basicPackage();
      hideOptions(package);
      final same = scenarioFromMap(package);
      expectRefused(
        codec.restore(sign(body), same),
        SaveProblem.noEndingReachable,
      );
    });
  });

  test('a save before the change still loads, untouched by the search', () {
    final newer = update(needImage);
    final before = Playthrough.start(engine);
    final loaded = codec.restore(codec.encode(before), newer) as Restored;
    expect(loaded.state.toJson(), {
      ...before.state.toJson(),
      'case_version': '1.1.0',
    });
    expect(historyOf(loaded.playthrough), historyOf(before));
  });

  group('a registered migration repairs it', () {
    final newer = update(needImage);
    final migrating = SaveCodec(caseMigrations: [repair()]);

    test('within the same major, keeping the history', () {
      final loaded =
          migrating.restore(codec.encode(atImage), newer) as Restored;
      expect(loaded.state.evidence, contains('ev_three'));
      expect(loaded.state.caseVersion, '1.1.0');
      expect(historyOf(loaded.playthrough), historyOf(atImage));
      final game = advance(loaded.playthrough, const SubmitRegion('rg_c'));
      expect(
        restored(migrating.restore(migrating.encode(game), newer)),
        game.state,
      );
    });

    test('once, and new flags still get their initial values', () {
      var runs = 0;
      final counted = SaveCodec(
        caseMigrations: [
          CaseMigration(
            caseId: 'fx_case',
            fromMajor: 1,
            toVersion: '1.1.0',
            migrate: (s) {
              runs++;
              return repair().migrate(s);
            },
          ),
        ],
      );
      final flagged = update((p) {
        needImage(p);
        (p['flags']! as List<Object?>).add({'id': 'fx_new', 'initial': 7});
      });
      final loaded =
          counted.restore(codec.encode(atImage), flagged) as Restored;
      expect(loaded.state.flags['fx_new'], 7);
      restored(counted.restore(counted.encode(loaded.playthrough), flagged));
      expect(runs, 1);
    });

    test('nearest first, when there are several', () {
      final order = <String>[];
      CaseMigration step(String to) => CaseMigration(
        caseId: 'fx_case',
        fromMajor: 1,
        toVersion: to,
        migrate: (s) {
          order.add(to);
          return s;
        },
      );
      final steps = SaveCodec(
        caseMigrations: [step('1.3.0'), step('1.1.0'), step('1.2.0')],
      );
      restored(steps.restore(codec.encode(atHub), versioned('1.2.5')));
      expect(order, ['1.1.0', '1.2.0']);
    });
  });

  group('counters', () {
    late final start = codec.encode(atHub);

    test('a reachable count is found', () {
      restored(codec.restore(start, counting(50)));
    });

    test('a loop that can never finish ends', () {
      // Above the target every value of the rising counter is the same.
      expectRefused(
        codec.restore(start, counting(50, blocked: true)),
        SaveProblem.noEndingReachable,
      );
    });

    test('a counter moved both ways without limit ends at the cap', () {
      // It falls in the loop and rises elsewhere, so no values can be merged.
      expectRefused(
        codec.restore(start, counting(50, by: -1)),
        SaveProblem.endingSearchTooLarge,
      );
    });

    test('a search over the cap is refused', () {
      expectRefused(
        codec.restore(start, counting(maxSearchStates * 2)),
        SaveProblem.endingSearchTooLarge,
      );
    });
  });

  group('engine version', () {
    List<int> from(Object? version) =>
        sign(bodyOf(codec.encode(atHub))..['engine_version'] = version);

    test('malformed is corrupt', () {
      for (final version in ['', 'x', '1.0', '1.0.0-a', '0.1.0\n', 1, null]) {
        expectRefused(
          codec.restore(from(version), engine.scenario),
          SaveProblem.corrupt,
          '$version',
        );
      }
    });

    test('newer than this engine is refused', () {
      for (final version in ['999.0.0', '0.1.1', '0.2.0']) {
        expectRefused(
          codec.restore(from(version), engine.scenario),
          SaveProblem.newerEngine,
          version,
        );
      }
    });

    test('older loads and is written with this version', () {
      final loaded = codec.restore(from('0.0.9'), engine.scenario) as Restored;
      expect(loaded.state, atHub.state);
      expect(
        bodyOf(codec.encode(loaded.playthrough))['engine_version'],
        engineVersion,
      );
    });
  });

  test('a refused save stays on disk with its backup', () async {
    final temp = Directory.systemTemp.createTempSync('upgrade');
    addTearDown(() => temp.deleteSync(recursive: true));
    final old = SaveFiles(temp.path);
    final opened = advance(atImage, const RequestHint());
    for (final step in [atImage, opened]) {
      expect(await old.save(engine.scenario, step), isA<SaveDone>());
    }
    Map<String, List<int>> snapshot() => {
      for (final file in temp.listSync(recursive: true).whereType<File>())
        file.path: file.readAsBytesSync(),
    };
    final before = snapshot();
    expect(before, hasLength(2));

    final newer = update(needImage);
    final store = SaveFiles(temp.path);
    final load = await store.load(newer) as LoadRefused;
    expect(load.main!.problem, SaveProblem.noEndingReachable);
    expect(load.backup!.problem, SaveProblem.noEndingReachable);
    final write = await store.save(newer, Playthrough.start(Engine(newer)));
    expect((write as SaveRefused).problem, SaveProblem.noEndingReachable);
    expect(snapshot(), before);

    final repaired = SaveFiles(
      temp.path,
      codec: SaveCodec(caseMigrations: [repair()]),
    );
    expect(await repaired.load(newer), isA<Loaded>());
  });
}
