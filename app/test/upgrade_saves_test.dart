/// Upgrade check: every kept save set of every case is restored on the current
/// package, as the app would (see `upgrade_support.dart`).
///
/// The cases and sets of a private checkout are given by CASES_DIR and
/// SAVES_DIR.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/src/save.dart' show readSigned, signJson;
import 'package:detective_engine/src/save_set.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/case_library.dart';
import 'package:game_app/ui/session/case_bundle.dart';

import 'upgrade_support.dart';

const _suffix = '.saves.gz';

/// Restores with another chapter in the opening of the history.
class _Rewriting extends SaveCodec {
  const _Rewriting();

  @override
  RestoreResult restore(List<int> bytes, Scenario scenario) {
    final result = super.restore(bytes, scenario);
    if (result is! Restored) return result;
    final game = result.playthrough;
    final journal = jsonDecode(jsonEncode(game.journalJson())) as Map;
    (((journal['steps'] as List).first as Map)['events'] as List).removeAt(0);
    return Restored(
      Playthrough.restore(
        game.engine,
        game.state,
        journal.cast<String, Object?>(),
        replay: false,
        runId: game.runId,
      ),
    );
  }
}

/// Restores what [edit] makes of a save, signed again.
class _Tampering extends SaveCodec {
  const _Tampering(this.edit);
  final void Function(Map<String, Object?> body) edit;

  @override
  RestoreResult restore(List<int> bytes, Scenario scenario) {
    final body = readSigned(bytes)!;
    edit(body);
    return super.restore(signJson(body), scenario);
  }
}

void main() {
  final cases = Platform.environment['CASES_DIR'] ?? '../scenarios';
  final saves = Platform.environment['SAVES_DIR'] ?? '../saves';
  // The app's own store, so that a migration it registers is used here.
  final codec = appSaves('unused').codec;

  group('kept save sets', () {
    final sets = [
      for (final file in Directory(
        saves,
      ).listSync(recursive: true).whereType<File>())
        if (file.path.endsWith(_suffix)) file,
    ]..sort((a, b) => a.path.compareTo(b.path));

    test('there is at least one', () => expect(sets, isNotEmpty));

    for (final file in sets) {
      final [name, fileName] = file.uri.pathSegments.sublist(
        file.uri.pathSegments.length - 2,
      );
      final version = fileName.substring(0, fileName.length - _suffix.length);
      test('$name $version still works', () {
        final set = readSaveLines(gzip.decode(file.readAsBytesSync()));
        final problems = checkSaves(
          bundlesOf('$cases/$name'),
          codec,
          version,
          set,
        );
        expect(problems, isEmpty, reason: problems.join('\n'));
      });
    }
  });

  group('on a made-up case, the check', () {
    Map<String, Object?> package() => jsonDecode(
      File('../packages/engine/test/fixtures/scenarios/basic.json')
          .readAsStringSync(),
    ) as Map<String, Object?>;

    List<Map<String, Object?>> list(Object? value) =>
        (value! as List<Object?>).cast();
    Map<String, Object?> entry(
      Map<String, Object?> p,
      String kind,
      String id,
    ) => list(p[kind]).firstWhere((e) => e['id'] == id);
    void remove(Object? items, String id) =>
        (items! as List<Object?>).removeWhere((e) => (e! as Map)['id'] == id);

    /// Every text key of the basic package, and one for a picture of it.
    Map<String, String> texts(Map<String, Object?> p) {
      final found = <String, String>{};
      void walk(Object? value, String name) {
        if (value is Map<String, Object?>) {
          value.forEach((key, child) => walk(child, key));
        } else if (value is List<Object?>) {
          for (final child in value) {
            walk(child, name);
          }
        } else if (name.endsWith('_key') || name == 'hints') {
          found[value! as String] = 'x';
        }
      }

      walk(p, '');
      return found;
    }

    CaseBundle bundle(
      Map<String, Object?> p, {
      Map<String, String>? locale,
      Set<String> files = const {'assets/one.png'},
    }) => CaseBundle.parse(
      caseJson: jsonEncode(p),
      localeJson: jsonEncode(locale ?? texts(p)),
      files: files,
    );

    /// Version 1.0.0, with a picture that is in a message and in a file.
    Map<String, Object?> first() {
      final p = package();
      entry(p, 'assets', 'as_one')['status'] = 'final';
      entry(p, 'nodes', 'n_intro')['asset'] = 'as_one';
      return p;
    }

    final set = buildSaveSet(bundle(first()).scenario).saves;

    List<String> after(
      void Function(Map<String, Object?>) edit, {
      SaveCodec codec = const SaveCodec(),
      Map<String, String>? locale,
      Set<String> files = const {'assets/one.png'},
      String version = '1.0.0',
      Map<String, List<int>>? saves,
      String packageVersion = '1.1.0',
    }) {
      final p = first();
      (p['case']! as Map<String, Object?>)['version'] = packageVersion;
      edit(p);
      return checkSaves(
        [bundle(p, locale: locale, files: files)],
        codec,
        version,
        saves ?? set,
      );
    }

    Matcher says(String save, String reason) =>
        contains(allOf(startsWith('1.0.0 $save: '), contains(reason)));

    test('passes an update that only adds', () {
      expect(set, hasLength(greaterThan(10)));
      final problems = after((p) {
        list(p['flags']).add({'id': 'fx_new', 'initial': 3});
        list(p['threads']).add({
          'id': 'th_new',
          'title_key': 't.th',
          'characters': ['fx_other'],
          'initially_unlocked': true,
        });
      });
      expect(problems, isEmpty);
    });

    test('names a removed node', () {
      final problems = after((p) {
        entry(p, 'nodes', 'n_intro')['next'] = 'n_hub';
        remove(p['nodes'], 'n_call');
      });
      expect(problems, says('node:n_call', 'refused, unknownId'));
    });

    test('names a removed option', () {
      final problems = after((p) {
        final options = entry(p, 'nodes', 'n_hub')['options'];
        remove(options, 'opt_contra');
        (list(options).last['when']! as Map<String, Object?>)['all'] = [
          {'puzzle_solved': 'pz_code'},
        ];
      });
      expect(problems, says('puzzle:pz_contra:solved', 'refused'));
    });

    /// [from] is removed and [to] takes every place it had.
    void rename(Object? value, String from, String to) {
      if (value is Map<String, Object?>) {
        for (final key in value.keys.toList()) {
          value[key] == from ? value[key] = to : rename(value[key], from, to);
        }
      } else if (value is List<Object?>) {
        for (final (i, child) in value.indexed) {
          child == from ? value[i] = to : rename(child, from, to);
        }
      }
    }

    test('names removed evidence', () {
      final problems = after((p) => rename(p, 'ev_three', 'ev_four'));
      expect(
        problems,
        says('node:n_end_good', "unknownId: 'ev_three' in evidence"),
      );
    });

    test('names a text key that is gone', () {
      final p = first();
      final problems = after(
        (p) => entry(p, 'nodes', 'n_call')['transcript_key'] = 't.call2',
        locale: texts(p)
          ..remove('t.call')
          ..['t.call2'] = 'x',
      );
      expect(problems, says('node:n_hub', "text 't.call' does not resolve"));
    });

    test('names an asset that is gone', () {
      final problems = after((p) => rename(p, 'as_one', 'as_two'));
      expect(problems, says('start', "media 'as_one' does not resolve"));
    });

    test('names a picture whose file is gone', () {
      final problems = after((p) {}, files: const {});
      expect(problems, says('start', "media 'as_one' does not resolve"));
    });

    test('names a state with no ending left', () {
      final problems = after((p) {
        final done = list(entry(p, 'nodes', 'n_hub')['options']).last;
        done['when'] = {'has_evidence': 'ev_three'};
      });
      expect(problems, says('node:n_hub', 'refused, noEndingReachable'));
    });

    test('names a state that a migration loses', () {
      final problems = after(
        (p) {},
        codec: SaveCodec(
          caseMigrations: [
            CaseMigration(
              caseId: 'fx_case',
              fromMajor: 1,
              toVersion: '1.1.0',
              migrate: (s) => {...s, 'timeline': <Object?>[]},
            ),
          ],
        ),
      );
      expect(problems, says('node:n_hub', "'timeline' changed"));
    });

    test('names a history that changed', () {
      final problems = after((p) {}, codec: const _Rewriting());
      expect(problems, says('node:n_hub', 'the history changed'));
    });

    // The kept saves are of 1.0.0, so what is saved again is of 1.1.0.
    bool isKept(Map<String, Object?> body) => body['case_version'] == '1.0.0';
    bool isFinished(Map<String, Object?> body) =>
        ((body['state']! as Map<String, Object?>)['node']! as String)
            .startsWith('n_end');

    List<String> tampered(void Function(Map<String, Object?>) edit) =>
        after((p) {}, codec: _Tampering(edit));

    test('names a run id changed on restore', () {
      final problems = tampered((body) {
        if (isKept(body)) body['run_id'] = 'other';
      });
      expect(
        problems,
        says('node:n_hub', 'the run id changed from save-set to other'),
      );
    });

    test('names a run id lost on restore', () {
      final problems = tampered((body) => body['run_id'] = null);
      expect(
        problems,
        says('node:n_hub', 'the run id changed from save-set to null'),
      );
    });

    test('names a run id changed only when saved again', () {
      final problems = tampered((body) {
        if (!isKept(body)) body['run_id'] = 'other';
      });
      expect(
        problems,
        says('node:n_hub', 'saved again the run id is other, not save-set'),
      );
    });

    test('names a run id changed only in the finished run', () {
      final problems = tampered((body) {
        if (!isKept(body) && isFinished(body)) body['run_id'] = 'other';
      });
      expect(
        problems,
        says('node:n_hub', 'finished and saved again the run id is other'),
      );
    });

    test('keeps a save of format 1 without a run id', () {
      final body = readSigned(set['node:n_hub']!)!
        ..['save_version'] = 1
        ..remove('run_id');
      final saves = {'old': signJson(body)};
      expect(after((p) {}, saves: saves), isEmpty);
      final given = after(
        (p) {},
        saves: saves,
        codec: _Tampering((body) {
          body['save_version'] = 2;
          body['run_id'] = 'other';
        }),
      );
      expect(given, says('old', 'the run id changed from null to other'));
    });

    test('names a save that is refused when saved again', () {
      final problems = tampered((body) {
        if (!isKept(body)) body['run_id'] = '';
      });
      expect(
        problems,
        says('node:n_hub', 'saved again it is refused, corrupt'),
      );
    });

    test('names a finished run that saves differently', () {
      final problems = tampered((body) {
        // As if by an older engine: the history is then not replayed.
        if (!isKept(body) && isFinished(body)) body['engine_version'] = '0.0.1';
      });
      expect(
        problems,
        says('node:n_hub', 'finished and saved again it restores differently'),
      );
    });

    test('names a current save with no way to an ending', () {
      // The same version, so restoring replays and searches for no ending.
      final problems = after((p) {
        final done = list(entry(p, 'nodes', 'n_hub')['options']).last;
        done['when'] = {'has_evidence': 'ev_three'};
      }, packageVersion: '1.0.0');
      expect(problems, says('node:n_hub', 'no ending can be reached'));
    });

    test('names a changed save', () {
      final changed = [...set['start']!];
      changed[changed.length - 3] ^= 1;
      final problems = after((p) {}, saves: {'start': changed});
      expect(problems, says('start', 'refused, corrupt'));
    });

    test('names a set of another version', () {
      expect(
        after((p) {}, version: '0.9.0'),
        contains('0.9.0 start: a save of version 1.0.0'),
      );
    });
  });
}
