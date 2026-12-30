/// Strict parser for `case.json`, mirroring `schema/scenario.schema.json`.
///
/// Anything not in the schema is refused. Deeper play analysis (reachability,
/// dead ends, solvability, text keys) belongs to the command-line validator.
library;

import 'dart:convert';

import 'code_normalisation.dart';
import 'limits.dart';
import 'scenario.dart';
import 'sha256.dart';
import 'scenario_exception.dart';
import 'strict_json.dart';
import 'version.dart';

/// Parses the text of a `case.json`. Throws [ScenarioException].
Scenario parseScenario(String caseJson, {String engine = engineVersion}) {
  final Object? decoded;
  try {
    decoded = jsonDecode(caseJson);
  } on FormatException catch (e) {
    throw ScenarioException(ScenarioError.invalidJson, '', e.message);
  }
  if (findDuplicateKey(caseJson) case final key?) {
    _fail(ScenarioError.duplicateKey, '', "object key '$key' appears twice");
  }
  return scenarioFromMap(decoded, engine: engine);
}

/// Parses an already decoded `case.json`. Throws [ScenarioException].
Scenario scenarioFromMap(Object? json, {String engine = engineVersion}) {
  _checkBounds(json, '', 1);
  return _Loader(engine).load(json);
}

/// Applies the limits of `limits.dart` to every value, before anything reads it.
void _checkBounds(Object? value, String path, int depth) {
  if (value is num) {
    if (value is! int || !isSafeInteger(value)) {
      _fail(
        ScenarioError.invalidValue,
        path,
        'a number must be an integer within +/-$maxSafeInteger',
      );
    }
    return;
  }
  if (value is! Map && value is! List) return;
  if (depth > maxJsonDepth) {
    _fail(ScenarioError.invalidValue, path, 'nested too deeply');
  }
  if (value is Map) {
    value.forEach((key, child) => _checkBounds(child, '$path.$key', depth + 1));
  } else if (value is List) {
    for (var i = 0; i < value.length; i++) {
      _checkBounds(value[i], '$path[$i]', depth + 1);
    }
  }
}

typedef _Reference = ({String collection, String id, String path});

Never _fail(ScenarioError error, String path, String message) =>
    throw ScenarioException(error, path, message);

/// One JSON object being read. [done] refuses fields nobody asked for.
class _Obj {
  _Obj(Object? value, this.path, this.refs)
    : map = value is Map<String, Object?>
          ? value
          : _fail(ScenarioError.invalidValue, path, 'expected an object');

  final Map<String, Object?> map;
  final String path;
  final List<_Reference> refs;
  final Set<String> _read = {};

  String at(String key) => path.isEmpty ? key : '$path.$key';

  bool has(String key) => map.containsKey(key);

  Object? take(String key) {
    _read.add(key);
    if (!map.containsKey(key)) {
      _fail(ScenarioError.invalidValue, at(key), 'required field is missing');
    }
    return map[key];
  }

  T value<T>(String key) {
    final v = take(key);
    if (v is T) return v;
    _fail(ScenarioError.invalidValue, at(key), 'expected $T');
  }

  _Obj object(String key) => _Obj(take(key), at(key), refs);

  String string(String key) => value<String>(key);

  String matching(String key, RegExp pattern) =>
      _match(take(key), at(key), pattern);

  String id(String key) => matching(key, idPattern);

  String textKey(String key) => matching(key, _textKeyPattern);

  String oneOf(String key, List<String> allowed) {
    final v = string(key);
    if (!allowed.contains(v)) {
      _fail(ScenarioError.unknownType, at(key), "unknown value '$v'");
    }
    return v;
  }

  /// An id that must exist in [collection]; checked after parsing.
  String ref(String key, String collection) {
    final v = id(key);
    refs.add((collection: collection, id: v, path: at(key)));
    return v;
  }

  Object flagValue(String key) {
    final v = take(key);
    if (v is bool || v is int) return v!;
    _fail(ScenarioError.invalidValue, at(key), 'expected boolean or integer');
  }

  List<T> list<T>(
    String key,
    T Function(Object? item, String path) read, {
    int min = 0,
  }) {
    final v = value<List<Object?>>(key);
    if (v.length < min) {
      _fail(ScenarioError.invalidValue, at(key), 'needs at least $min items');
    }
    return List.unmodifiable([
      for (var i = 0; i < v.length; i++) read(v[i], '${at(key)}[$i]'),
    ]);
  }

  List<T> objects<T>(String key, T Function(_Obj o) read, {int min = 0}) =>
      list(key, (item, path) {
        final o = _Obj(item, path, refs);
        final result = read(o);
        o.done();
        return result;
      }, min: min);

  List<String> refList(String key, String collection, {int min = 0}) =>
      list(key, (item, path) {
        final v = _match(item, path, idPattern);
        refs.add((collection: collection, id: v, path: path));
        return v;
      }, min: min);

  void done() {
    for (final key in map.keys) {
      if (!_read.contains(key)) {
        _fail(ScenarioError.unknownField, at(key), 'field is not allowed');
      }
    }
  }
}

/// The form of every id in a package, the case id included.
final idPattern = RegExp(r'^[a-z][a-z0-9_]{1,63}$');
final _textKeyPattern = RegExp(r'^[a-z0-9_]+(\.[a-z0-9_]+)*$');
final _localePattern = RegExp(r'^[A-Za-z0-9_-]+$');

String _match(Object? v, String path, RegExp pattern) {
  if (v is String && pattern.hasMatch(v)) return v;
  _fail(ScenarioError.invalidValue, path, "'$v' does not match the format");
}

/// Keys items by id, refusing repeats.
Map<String, T> _byId<T>(List<T> items, String Function(T) id, String path) {
  final map = <String, T>{};
  for (final item in items) {
    if (map.containsKey(id(item))) {
      _fail(ScenarioError.duplicateId, path, "'${id(item)}' is used twice");
    }
    map[id(item)] = item;
  }
  return Map.unmodifiable(map);
}

const _imageSuffixes = ['.webp', '.png', '.jpg', '.jpeg'];

/// The first engine that gives a score.
const _scoreEngineMin = '0.1.1';

/// The first engine that charges for hints.
const _hintCostEngineMin = '0.1.2';

class _Loader {
  _Loader(this.engine);

  final String engine;
  final List<_Reference> refs = [];

  Scenario load(Object? json) {
    final root = _Obj(json, '', refs);
    // Version and engine range first: a newer package must say so, rather
    // than fail on the first field this engine does not know.
    final schema = root.take('schema_version');
    if (schema != schemaVersion) {
      _fail(
        ScenarioError.unsupportedSchemaVersion,
        'schema_version',
        "'$schema' is not supported; this engine reads $schemaVersion",
      );
    }
    final info = _info(root.object('case'));
    final characters = _byId(
      root.objects('characters', _character, min: 2),
      (c) => c.id,
      'characters',
    );
    final assets = _byId(root.objects('assets', _asset), (a) => a.id, 'assets');
    final flagList = root.objects('flags', (o) {
      if (o.has('note')) o.string('note');
      return (id: o.id('id'), initial: o.flagValue('initial'));
    });
    final flags = _byId(flagList, (f) => f.id, 'flags');
    final evidence = _byId(
      root.objects('evidence', _evidence, min: 1),
      (e) => e.id,
      'evidence',
    );
    final timeline = _byId(
      root.objects(
        'timeline',
        (o) => TimelineEntry(
          o.id('id'),
          o.value<int>('order'),
          o.textKey('time_key'),
          o.textKey('text_key'),
        ),
      ),
      (t) => t.id,
      'timeline',
    );
    final chapters = _byId(
      root.objects(
        'chapters',
        (o) =>
            Chapter(o.id('id'), o.textKey('title_key'), o.textKey('goal_key')),
        min: 1,
      ),
      (c) => c.id,
      'chapters',
    );
    final threads = _byId(
      root.objects(
        'threads',
        (o) => ChatThread(
          o.id('id'),
          o.textKey('title_key'),
          o.refList('characters', 'characters', min: 1),
          o.value<bool>('initially_unlocked'),
        ),
        min: 1,
      ),
      (t) => t.id,
      'threads',
    );
    final nodes = _byId(
      root.objects('nodes', _node, min: 1),
      (n) => n.id,
      'nodes',
    );
    final puzzles = _byId(
      root.objects('puzzles', _puzzle),
      (p) => p.id,
      'puzzles',
    );
    final endings = _byId(
      root.objects(
        'endings',
        (o) => Ending(
          o.id('id'),
          o.oneOf('kind', const ['full', 'partial', 'wrong']),
          o.textKey('title_key'),
          o.textKey('text_key'),
        ),
        min: 1,
      ),
      (e) => e.id,
      'endings',
    );
    final scoring = root.has('scoring')
        ? _scoring(root.object('scoring'))
        : null;
    root.done();

    _checkReferences({
      'characters': characters,
      'assets': assets,
      'flags': flags,
      'evidence': evidence,
      'timeline': timeline,
      'chapters': chapters,
      'threads': threads,
      'nodes': nodes,
      'puzzles': puzzles,
      'endings': endings,
    });
    final scenario = Scenario(
      info: info,
      characters: characters,
      assets: assets,
      flags: Map.unmodifiable({for (final f in flagList) f.id: f.initial}),
      evidence: evidence,
      timeline: timeline,
      chapters: chapters,
      threads: threads,
      nodes: nodes,
      puzzles: puzzles,
      endings: endings,
      scoring: scoring,
    );
    _checkScoring(scenario);
    _checkPuzzleNodes(scenario);
    _checkComparedPictures(scenario);
    _checkFlagTypes(scenario);
    return scenario;
  }

  void _checkReferences(Map<String, Map<String, Object?>> collections) {
    for (final r in refs) {
      if (!collections[r.collection]!.containsKey(r.id)) {
        _fail(
          ScenarioError.missingReference,
          r.path,
          "'${r.id}' is not an id in ${r.collection}",
        );
      }
    }
  }

  String _version(_Obj o, String key) {
    final v = o.take(key);
    if (v is String && isVersion(v)) return v;
    _fail(ScenarioError.invalidValue, o.at(key), "'$v' is not a version");
  }

  CaseInfo _info(_Obj o) {
    final range = o.object('engine');
    final min = _version(range, 'min');
    final max = _version(range, 'max_exclusive');
    range.done();
    if (compareVersions(engine, min) < 0 || compareVersions(engine, max) >= 0) {
      _fail(
        ScenarioError.unsupportedEngine,
        'case.engine',
        'needs engine >= $min and < $max; this is $engine',
      );
    }
    final access = o.object('access');
    final productId = access.oneOf('type', const ['free', 'paid']) == 'paid'
        ? access.id('product_id')
        : null;
    access.done();
    final locales = o.list(
      'locales',
      (item, path) => _match(item, path, _localePattern),
      min: 1,
    );
    final defaultLocale = o.string('default_locale');
    if (!locales.contains(defaultLocale)) {
      _fail(
        ScenarioError.missingReference,
        o.at('default_locale'),
        "'$defaultLocale' is not listed in locales",
      );
    }
    final minutes = o.value<int>('estimated_minutes');
    if (minutes < 1) {
      _fail(
        ScenarioError.invalidValue,
        o.at('estimated_minutes'),
        'must be at least 1',
      );
    }
    final info = CaseInfo(
      id: o.id('id'),
      version: _version(o, 'version'),
      engineMin: min,
      engineMaxExclusive: max,
      titleKey: o.textKey('title_key'),
      summaryKey: o.textKey('summary_key'),
      theme: o.id('theme'),
      estimatedMinutes: minutes,
      defaultLocale: defaultLocale,
      locales: locales,
      productId: productId,
      startChapter: o.ref('start_chapter', 'chapters'),
      startNode: o.ref('start_node', 'nodes'),
    );
    o.done();
    return info;
  }

  Character _character(_Obj o) => Character(
    id: o.id('id'),
    nameKey: o.textKey('name_key'),
    roleKey: o.textKey('role_key'),
    bioKey: o.has('bio_key') ? o.textKey('bio_key') : null,
    avatar: o.has('avatar') ? o.ref('avatar', 'assets') : null,
    isPlayer: o.has('is_player') && o.value<bool>('is_player'),
  );

  Asset _asset(_Obj o) {
    final path = o.string('path');
    if (path.contains('\\') ||
        path.contains('\u0000') ||
        // Half a surrogate pair cannot be part of a file name.
        path.runes.any((c) => c >= 0xD800 && c <= 0xDFFF) ||
        RegExp(r'^[A-Za-z]:').hasMatch(path) ||
        // The app finds a file only under the path exactly as written. An
        // empty part also means an empty or absolute path.
        path.split('/').any(const {'', '.', '..'}.contains)) {
      _fail(
        ScenarioError.invalidValue,
        o.at('path'),
        "'$path' is not a plain relative path in the package",
      );
    }
    final id = o.id('id');
    final kind = o.oneOf('kind', const ['image', 'audio', 'video']);
    final altKey = o.textKey('alt_key');
    final status = o.oneOf('status', const ['planned', 'final']);
    // As in the validator: nothing decodes or plays audio or video yet.
    if (status != 'planned' &&
        (kind != 'image' || !_imageSuffixes.any(path.endsWith))) {
      _fail(
        ScenarioError.invalidValue,
        o.at('path'),
        "'$path' is finished: only kind 'image' ending in "
        "${_imageSuffixes.join(', ')} can ship",
      );
    }
    return Asset(id, kind, path, altKey, status);
  }

  Evidence _evidence(_Obj o) => Evidence(
    o.id('id'),
    o.oneOf('kind', const [
      'photo',
      'document',
      'log',
      'message',
      'recording',
      'object',
    ]),
    o.textKey('title_key'),
    o.textKey('body_key'),
    o.has('asset') ? o.ref('asset', 'assets') : null,
  );

  /// With [score], the conditions of a score criterion are allowed too, but
  /// not inside `not`: a score assumes that doing better never loses points.
  Condition _condition(Object? json, String path, {bool score = false}) {
    final o = _Obj(json, path, refs);
    final Condition result;
    Condition inner(Object? json, String path) =>
        _condition(json, path, score: score);
    if (o.has('all')) {
      result = AllOf(o.list('all', inner, min: 1));
    } else if (o.has('any')) {
      result = AnyOf(o.list('any', inner, min: 1));
    } else if (o.has('not')) {
      result = Not(_condition(o.take('not'), o.at('not')));
    } else if (score && o.has('wrong_answers_at_most')) {
      final wrong = o.object('wrong_answers_at_most');
      final count = wrong.value<int>('count');
      if (count < 0) {
        _fail(
          ScenarioError.invalidValue,
          wrong.at('count'),
          'must not be negative',
        );
      }
      result = WrongAnswersAtMost(wrong.ref('puzzle', 'puzzles'), count);
      wrong.done();
    } else if (score && o.has('report_correct')) {
      // Checked against the accusation's fields by _checkScoring.
      final fields = o.list(
        'report_correct',
        (item, path) => _match(item, path, idPattern),
        min: 1,
      );
      _byId(fields, (f) => f, o.at('report_correct'));
      result = ReportCorrect(fields);
    } else if (o.has('flag')) {
      result = FlagIs(
        o.ref('flag', 'flags'),
        FlagOp.values.byName(o.oneOf('op', const ['eq', 'gte', 'lte'])),
        o.flagValue('value'),
      );
    } else if (o.has('has_evidence')) {
      result = HasEvidence(o.ref('has_evidence', 'evidence'));
    } else if (o.has('puzzle_solved')) {
      result = PuzzleIsSolved(o.ref('puzzle_solved', 'puzzles'));
    } else if (o.has('visited')) {
      result = Visited(o.ref('visited', 'nodes'));
    } else {
      _fail(ScenarioError.unknownType, path, 'unknown condition ${o.map.keys}');
    }
    o.done();
    return result;
  }

  int _positive(_Obj o, String key) {
    final v = o.value<int>(key);
    if (v >= 1) return v;
    _fail(ScenarioError.invalidValue, o.at(key), 'must be at least 1');
  }

  Scoring _scoring(_Obj o) {
    final version = _positive(o, 'version');
    final sections = o.objects('sections', (s) {
      return ScoreSection(
        s.id('id'),
        s.textKey('title_key'),
        s.objects(
          'criteria',
          (c) => ScoreCriterion(
            c.id('id'),
            _positive(c, 'points'),
            _condition(c.take('when'), c.at('when'), score: true),
            metKey: c.has('met_key') ? c.textKey('met_key') : null,
            missedKey: c.has('missed_key') ? c.textKey('missed_key') : null,
          ),
          min: 1,
        ),
      );
    }, min: 1);
    final hintCost = o.has('hint_cost')
        ? _hintCost(o.object('hint_cost'))
        : null;
    o.done();
    final criteria = [for (final s in sections) ...s.criteria];
    _byId(sections, (s) => s.id, o.at('sections'));
    _byId(criteria, (c) => c.id, o.at('sections'));
    // Each is checked first, so that the sum cannot wrap round to the total.
    var left = scoreTotal;
    for (final c in criteria) {
      left = c.points > left ? -1 : left - c.points;
      if (left < 0) break;
    }
    if (left != 0) {
      _fail(
        ScenarioError.invalidValue,
        o.at('sections'),
        'the points of all criteria must add up to $scoreTotal',
      );
    }
    return Scoring(
      version,
      sections,
      sha256: sha256Hex(utf8.encode(canonicalJson(o.map))),
      hintCost: hintCost,
    );
  }

  HintCost _hintCost(_Obj o) {
    final points = _positive(o, 'points');
    final max = _positive(o, 'max');
    if (max < points || max > scoreTotal) {
      _fail(
        ScenarioError.invalidValue,
        o.at('max'),
        'must be from points to $scoreTotal',
      );
    }
    o.done();
    return HintCost(points: points, max: max);
  }

  /// A score speaks of one report: the state just before it, and its fields.
  /// So a scored case has at most one accusation puzzle.
  void _checkScoring(Scenario s) {
    final scoring = s.scoring;
    if (scoring == null) return;
    if (compareVersions(s.info.engineMin, _scoreEngineMin) < 0) {
      _fail(
        ScenarioError.invalidValue,
        'case.engine.min',
        'a scored case needs engine.min $_scoreEngineMin or higher',
      );
    }
    if (scoring.hintCost != null &&
        compareVersions(s.info.engineMin, _hintCostEngineMin) < 0) {
      _fail(
        ScenarioError.invalidValue,
        'case.engine.min',
        'a case with hint_cost needs engine.min $_hintCostEngineMin or higher',
      );
    }
    final accusations = s.puzzles.values.whereType<AccusationPuzzle>().toList();
    if (accusations.length > 1) {
      _fail(
        ScenarioError.invalidPuzzle,
        'scoring',
        'a scored case has at most one accusation puzzle',
      );
    }
    final fields = {
      for (final puzzle in accusations)
        for (final field in puzzle.fields) field.id,
    };
    void check(Condition condition, String path) {
      switch (condition) {
        case AllOf(:final conditions) || AnyOf(:final conditions):
          for (final c in conditions) {
            check(c, path);
          }
        case Not(condition: final inner):
          check(inner, path);
        case WrongAnswersAtMost(:final puzzle):
          if (s.puzzles[puzzle] is AccusationPuzzle) {
            _fail(
              ScenarioError.invalidPuzzle,
              path,
              "'$puzzle' is an accusation; its answers are never 'wrong'",
            );
          }
        case ReportCorrect(fields: final named):
          for (final field in named) {
            if (!fields.contains(field)) {
              _fail(
                ScenarioError.missingReference,
                path,
                "'$field' is not a field of the accusation",
              );
            }
          }
        case FlagIs() || HasEvidence() || PuzzleIsSolved() || Visited():
          break;
      }
    }

    for (final section in scoring.sections) {
      for (final criterion in section.criteria) {
        check(criterion.when, 'scoring.${criterion.id}.when');
      }
    }
  }

  List<Effect> _effects(_Obj o, String key) =>
      o.has(key) ? o.objects(key, _effect) : const [];

  Effect _effect(_Obj o) {
    if (o.has('set_flag')) {
      return SetFlag(o.ref('set_flag', 'flags'), o.flagValue('value'));
    }
    if (o.has('add_to_flag')) {
      return AddToFlag(o.ref('add_to_flag', 'flags'), o.value<int>('by'));
    }
    if (o.has('add_evidence')) {
      return AddEvidence(o.ref('add_evidence', 'evidence'));
    }
    if (o.has('reveal_timeline')) {
      return RevealTimeline(o.ref('reveal_timeline', 'timeline'));
    }
    if (o.has('unlock_thread')) {
      return UnlockThread(o.ref('unlock_thread', 'threads'));
    }
    if (o.has('enter_chapter')) {
      return EnterChapter(o.ref('enter_chapter', 'chapters'));
    }
    _fail(ScenarioError.unknownType, o.path, 'unknown effect ${o.map.keys}');
  }

  Node _node(_Obj o) {
    final id = o.id('id');
    final effects = _effects(o, 'effects');
    String? asset() => o.has('asset') ? o.ref('asset', 'assets') : null;
    switch (o.string('type')) {
      case 'message':
        return MessageNode(
          id,
          effects,
          thread: o.ref('thread', 'threads'),
          from: o.ref('from', 'characters'),
          textKey: o.textKey('text_key'),
          asset: asset(),
          next: o.ref('next', 'nodes'),
        );
      case 'call':
        return CallNode(
          id,
          effects,
          from: o.ref('from', 'characters'),
          transcriptKey: o.textKey('transcript_key'),
          asset: asset(),
          next: o.ref('next', 'nodes'),
        );
      case 'choice':
        final options = o.objects(
          'options',
          (option) => ChoiceOption(
            id: option.id('id'),
            textKey: option.textKey('text_key'),
            next: option.ref('next', 'nodes'),
            effects: _effects(option, 'effects'),
            once: option.has('once') && option.value<bool>('once'),
            when: option.has('when')
                ? _condition(option.take('when'), option.at('when'))
                : null,
          ),
          min: 1,
        );
        _byId(options, (option) => option.id, o.at('options'));
        return ChoiceNode(
          id,
          effects,
          thread: o.ref('thread', 'threads'),
          options: options,
        );
      case 'puzzle':
        return PuzzleNode(
          id,
          effects,
          puzzle: o.ref('puzzle', 'puzzles'),
          next: o.has('next') ? o.ref('next', 'nodes') : null,
        );
      case 'branch':
        return BranchNode(
          id,
          effects,
          cases: o.objects(
            'cases',
            (c) => BranchCase(
              _condition(c.take('when'), c.at('when')),
              c.ref('next', 'nodes'),
            ),
            min: 1,
          ),
          otherwise: o.ref('else', 'nodes'),
        );
      case 'ending':
        return EndingNode(id, effects, ending: o.ref('ending', 'endings'));
      case final type:
        _fail(
          ScenarioError.unknownType,
          o.at('type'),
          "unknown node type '$type'",
        );
    }
  }

  Labelled _labelled(_Obj o) => Labelled(o.id('id'), o.textKey('label_key'));

  List<Labelled> _labelledList(_Obj o, String key, int min) {
    final items = o.objects(key, _labelled, min: min);
    _byId(items, (item) => item.id, o.at(key));
    return items;
  }

  Puzzle _puzzle(_Obj o) {
    final id = o.id('id');
    final prompt = o.textKey('prompt_key');
    final hints = o.list(
      'hints',
      (item, path) => _match(item, path, _textKeyPattern),
      min: 3,
    );
    if (hints.length != 3) {
      _fail(ScenarioError.invalidValue, o.at('hints'), 'needs exactly 3 hints');
    }
    final onSolve = _effects(o, 'on_solve');

    void offered(String solution, Iterable<String> pool) {
      if (!pool.contains(solution)) {
        _fail(
          ScenarioError.invalidPuzzle,
          o.at('solution'),
          "solution '$solution' is not offered",
        );
      }
    }

    switch (o.string('type')) {
      case 'code':
        final normalize =
            !o.has('normalize_digits') || o.value<bool>('normalize_digits');
        final solutions = o.list('solutions', (item, path) {
          if (item is String &&
              item.runes.length <= maxCodeAnswerLength &&
              normalizeCode(item, digits: normalize).isNotEmpty) {
            return item;
          }
          _fail(
            ScenarioError.invalidPuzzle,
            path,
            'empty, too long or not a string',
          );
        }, min: 1);
        return CodePuzzle(
          id,
          prompt,
          hints,
          onSolve,
          solutions: solutions,
          normalizeDigits: normalize,
        );
      case 'order':
        final items = _labelledList(o, 'items', 3);
        final solution = o.list(
          'solution',
          (item, path) => _match(item, path, idPattern),
          min: 3,
        );
        if (solution.length != items.length ||
            solution.toSet().length != items.length ||
            !items.every((item) => solution.contains(item.id))) {
          _fail(
            ScenarioError.invalidPuzzle,
            o.at('solution'),
            'must list every item exactly once',
          );
        }
        return OrderPuzzle(
          id,
          prompt,
          hints,
          onSolve,
          items: items,
          solution: solution,
        );
      case 'contradiction':
        final candidates = o.refList('candidates', 'evidence', min: 3);
        _byId(candidates, (c) => c, o.at('candidates'));
        final solution = o.id('solution');
        offered(solution, candidates);
        return ContradictionPuzzle(
          id,
          prompt,
          hints,
          onSolve,
          statementKey: o.textKey('statement_key'),
          character: o.ref('character', 'characters'),
          candidates: candidates,
          solution: solution,
        );
      case 'image_compare':
        final regions = _labelledList(o, 'regions', 3);
        final solution = o.id('solution');
        offered(solution, regions.map((r) => r.id));
        final compared = o.refList('evidence', 'evidence', min: 2);
        _byId(compared, (e) => e, o.at('evidence'));
        return ImageComparePuzzle(
          id,
          prompt,
          hints,
          onSolve,
          evidence: compared,
          regions: regions,
          solution: solution,
        );
      case 'accusation':
        final fields = o.objects('fields', (f) {
          final options = _labelledList(f, 'options', 2);
          final solution = f.id('solution');
          if (!options.any((option) => option.id == solution)) {
            _fail(
              ScenarioError.invalidPuzzle,
              f.at('solution'),
              "solution '$solution' is not an option",
            );
          }
          return AccusationField(
            f.id('id'),
            f.textKey('prompt_key'),
            options,
            solution,
          );
        }, min: 2);
        final names = _byId(fields, (f) => f.id, o.at('fields'));
        final outcomes = o.objects('outcomes', (outcome) {
          final required = outcome.list(
            'requires_correct',
            (item, path) => _match(item, path, idPattern),
          );
          if (!required.every(names.containsKey)) {
            _fail(
              ScenarioError.invalidPuzzle,
              outcome.at('requires_correct'),
              'names a field that does not exist',
            );
          }
          return Outcome(required, outcome.ref('next', 'nodes'));
        }, min: 2);
        if (outcomes.last.requiresCorrect.isNotEmpty) {
          _fail(
            ScenarioError.invalidPuzzle,
            o.at('outcomes'),
            'the last outcome must require nothing',
          );
        }
        return AccusationPuzzle(
          id,
          prompt,
          hints,
          onSolve,
          fields: fields,
          outcomes: outcomes,
        );
      case final type:
        _fail(
          ScenarioError.unknownType,
          o.at('type'),
          "unknown puzzle type '$type'",
        );
    }
  }

  void _checkPuzzleNodes(Scenario s) {
    for (final node in s.nodes.values.whereType<PuzzleNode>()) {
      final accusation = s.puzzles[node.puzzle] is AccusationPuzzle;
      if (accusation == (node.next != null)) {
        _fail(
          ScenarioError.invalidPuzzle,
          'nodes[${node.id}]',
          accusation
              ? "an accusation node takes no 'next'"
              : "a puzzle node needs 'next'",
        );
      }
    }
  }

  /// An image comparison shows pictures, so everything it compares has one.
  void _checkComparedPictures(Scenario s) {
    for (final puzzle in s.puzzles.values.whereType<ImageComparePuzzle>()) {
      for (final id in puzzle.evidence) {
        if (s.assets[s.evidence[id]!.asset]?.kind != 'image') {
          _fail(
            ScenarioError.invalidPuzzle,
            'puzzles[${puzzle.id}].evidence',
            "'$id' has no image asset",
          );
        }
      }
    }
  }

  void _checkFlagTypes(Scenario s) {
    void check(String flag, bool ok) {
      if (!ok) {
        _fail(
          ScenarioError.flagType,
          'flags[$flag]',
          'used with a value or operator of the wrong type',
        );
      }
    }

    bool sameType(String flag, Object value) =>
        (s.flags[flag] is int) == (value is int);

    void condition(Condition c) {
      switch (c) {
        case AllOf(:final conditions) || AnyOf(:final conditions):
          conditions.forEach(condition);
        case Not(condition: final inner):
          condition(inner);
        case FlagIs(:final flag, :final op, :final value):
          check(
            flag,
            sameType(flag, value) && (op == FlagOp.eq || s.flags[flag] is int),
          );
        case HasEvidence() || PuzzleIsSolved() || Visited() || ScoreCondition():
          break;
      }
    }

    void effects(List<Effect> list) {
      for (final e in list) {
        switch (e) {
          case SetFlag(:final flag, :final value):
            check(flag, sameType(flag, value));
          case AddToFlag(:final flag):
            check(flag, s.flags[flag] is int);
          case AddEvidence() ||
              RevealTimeline() ||
              UnlockThread() ||
              EnterChapter():
            break;
        }
      }
    }

    for (final node in s.nodes.values) {
      effects(node.effects);
      switch (node) {
        case ChoiceNode(:final options):
          for (final option in options) {
            effects(option.effects);
            if (option.when case final guard?) condition(guard);
          }
        case BranchNode(:final cases):
          for (final c in cases) {
            condition(c.when);
          }
        case MessageNode() || CallNode() || PuzzleNode() || EndingNode():
          break;
      }
    }
    for (final puzzle in s.puzzles.values) {
      effects(puzzle.onSolve);
    }
    for (final section in s.scoring?.sections ?? const <ScoreSection>[]) {
      for (final criterion in section.criteria) {
        condition(criterion.when);
      }
    }
  }
}
