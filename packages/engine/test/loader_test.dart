import 'dart:convert';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'support.dart';

typedef Package = Map<String, Object?>;

Matcher refusedWith(ScenarioError error) =>
    throwsA(isA<ScenarioException>().having((e) => e.error, 'error', error));

Package object(Object? value) => value! as Package;
List<Object?> items(Object? value) => value! as List<Object?>;

void main() {
  test('loads the neutral fixture', () {
    final scenario = scenarioFromMap(basicPackage());
    expect(scenario.nodes, hasLength(11));
    expect(scenario.puzzles, hasLength(5));
    expect(() => scenario.nodes.clear(), throwsUnsupportedError);
  });

  Package node(Package p, String id) => entry(p, 'nodes', id);
  Package puzzle(Package p, String id) => entry(p, 'puzzles', id);
  Package info(Package p) => object(p['case']);

  final broken = <String, (ScenarioError, void Function(Package))>{
    'schema version': (
      ScenarioError.unsupportedSchemaVersion,
      (p) => p['schema_version'] = '9.0.0',
    ),
    'engine too old': (
      ScenarioError.unsupportedEngine,
      (p) => info(p)['engine'] = {'min': '0.2.0', 'max_exclusive': '0.3.0'},
    ),
    'engine too new': (
      ScenarioError.unsupportedEngine,
      (p) => info(p)['engine'] = {'min': '0.0.1', 'max_exclusive': '0.1.0'},
    ),
    'unknown top field': (ScenarioError.unknownField, (p) => p['script'] = 'x'),
    'unknown node field': (
      ScenarioError.unknownField,
      (p) => node(p, 'n_intro')['delay'] = 1,
    ),
    'unknown node type': (
      ScenarioError.unknownType,
      (p) => node(p, 'n_intro')['type'] = 'video_call',
    ),
    'unknown puzzle type': (
      ScenarioError.unknownType,
      (p) => puzzle(p, 'pz_code')['type'] = 'maze',
    ),
    'unknown effect': (
      ScenarioError.unknownType,
      (p) => node(p, 'n_intro')['effects'] = [
        {'run': 'x'},
      ],
    ),
    'two effects in one': (
      ScenarioError.unknownField,
      (p) => node(p, 'n_intro')['effects'] = [
        {'add_evidence': 'ev_one', 'unlock_thread': 'th_open'},
      ],
    ),
    'unknown condition': (
      ScenarioError.unknownType,
      (p) => object(items(node(p, 'n_branch')['cases']).first)['when'] = {
        'eval': '1 == 1',
      },
    ),
    'unknown operator': (
      ScenarioError.unknownType,
      (p) => object(items(node(p, 'n_branch')['cases']).first)['when'] = {
        'flag': 'fx_count',
        'op': 'gt',
        'value': 1,
      },
    ),
    'condition nested too deeply': (
      ScenarioError.invalidValue,
      (p) {
        Object condition = {'has_evidence': 'ev_one'};
        for (var i = 0; i < 100; i++) {
          condition = {'not': condition};
        }
        object(items(node(p, 'n_branch')['cases']).first)['when'] = condition;
      },
    ),
    'missing field': (
      ScenarioError.invalidValue,
      (p) => node(p, 'n_intro').remove('next'),
    ),
    'wrong type': (
      ScenarioError.invalidValue,
      (p) => node(p, 'n_intro')['next'] = 3,
    ),
    'not an object': (
      ScenarioError.invalidValue,
      (p) => items(p['nodes']).add('n_more'),
    ),
    'fractional flag': (
      ScenarioError.invalidValue,
      (p) => entry(p, 'flags', 'fx_count')['initial'] = 1.5,
    ),
    'bad id': (
      ScenarioError.invalidValue,
      (p) => node(p, 'n_intro')['id'] = 'N/1',
    ),
    'two hints': (
      ScenarioError.invalidValue,
      (p) => puzzle(p, 'pz_code')['hints'] = ['t.h', 't.h'],
    ),
    'asset outside package': (
      ScenarioError.invalidValue,
      (p) => p['assets'] = [
        {
          'id': 'as_one',
          'kind': 'image',
          'path': '../x.png',
          'alt_key': 't.a',
          'status': 'planned',
        },
      ],
    ),
    'duplicate node': (
      ScenarioError.duplicateId,
      (p) => items(p['nodes']).add(node(p, 'n_intro')),
    ),
    'duplicate option': (
      ScenarioError.duplicateId,
      (p) {
        final options = items(node(p, 'n_hub')['options']);
        options.add(options.first);
      },
    ),
    'missing next': (
      ScenarioError.missingReference,
      (p) => node(p, 'n_intro')['next'] = 'n_none',
    ),
    'missing start': (
      ScenarioError.missingReference,
      (p) => info(p)['start_node'] = 'n_none',
    ),
    'missing evidence in effect': (
      ScenarioError.missingReference,
      (p) => node(p, 'n_intro')['effects'] = [
        {'add_evidence': 'ev_none'},
      ],
    ),
    'missing flag in condition': (
      ScenarioError.missingReference,
      (p) => object(items(node(p, 'n_branch')['cases']).first)['when'] = {
        'flag': 'fx_none',
        'op': 'eq',
        'value': 1,
      },
    ),
    'missing default locale': (
      ScenarioError.missingReference,
      (p) => info(p)['default_locale'] = 'en',
    ),
    'solution not offered': (
      ScenarioError.invalidPuzzle,
      (p) => puzzle(p, 'pz_image')['solution'] = 'rg_z',
    ),
    'order not a permutation': (
      ScenarioError.invalidPuzzle,
      (p) => puzzle(p, 'pz_order')['solution'] = ['it_a', 'it_a', 'it_b'],
    ),
    'empty code': (
      ScenarioError.invalidPuzzle,
      (p) => puzzle(p, 'pz_code')['solutions'] = ['  '],
    ),
    'no fallback outcome': (
      ScenarioError.invalidPuzzle,
      (p) => object(
        items(puzzle(p, 'pz_report')['outcomes']).last,
      )['requires_correct'] = ['f_one'],
    ),
    'accusation with next': (
      ScenarioError.invalidPuzzle,
      (p) => node(p, 'n_report')['next'] = 'n_hub',
    ),
    'puzzle without next': (
      ScenarioError.invalidPuzzle,
      (p) => node(p, 'n_code').remove('next'),
    ),
    'flag set to wrong type': (
      ScenarioError.flagType,
      (p) => node(p, 'n_intro')['effects'] = [
        {'set_flag': 'fx_on', 'value': 1},
      ],
    ),
    'adding to a boolean': (
      ScenarioError.flagType,
      (p) => node(p, 'n_intro')['effects'] = [
        {'add_to_flag': 'fx_on', 'by': 1},
      ],
    ),
    'ordering a boolean': (
      ScenarioError.flagType,
      (p) => object(items(node(p, 'n_branch')['cases']).first)['when'] = {
        'flag': 'fx_on',
        'op': 'gte',
        'value': true,
      },
    ),
    'start in a locked thread': (
      ScenarioError.cannotStart,
      (p) => node(p, 'n_intro')['thread'] = 'th_locked',
    ),
  };

  broken.forEach((name, c) {
    test('refuses: $name', () {
      final package = basicPackage();
      c.$2(package);
      expect(() => engineFor(package), refusedWith(c.$1));
    });
  });

  test('refuses text that is not a JSON object', () {
    expect(() => parseScenario('{'), refusedWith(ScenarioError.invalidJson));
    expect(() => parseScenario('[]'), refusedWith(ScenarioError.invalidValue));
  });

  test('parses text', () {
    expect(parseScenario(jsonEncode(basicPackage())).info.id, 'fx_case');
  });
}
