/// A bundled case package: the parsed scenario, its texts and its media.
library;

import 'dart:convert';

import 'package:detective_engine/detective_engine.dart';
import 'package:flutter/services.dart';

import '../strings.dart';

/// A media reference of the case. Without [assetKey] show a placeholder that
/// says [alt].
class CaseMedia {
  const CaseMedia({required this.alt, this.kind, this.assetKey});

  final String alt;

  /// The schema's kind (`image`, `audio`, ...). Null for an unknown id.
  final String? kind;

  /// Key in the asset bundle. Null if the file is planned or not bundled.
  final String? assetKey;

  bool get available => assetKey != null;
}

class CaseBundle {
  CaseBundle._(this.engine, this._texts, this._prefix, this._files);

  /// [files] are the bundled asset keys and [prefix] the package's part of
  /// them. Throws [FormatException] or [ScenarioException] on a bad package.
  factory CaseBundle.parse({
    required String caseJson,
    required String localeJson,
    String prefix = '',
    Set<String> files = const {},
  }) {
    final texts = _parseTexts(localeJson);
    return CaseBundle._(Engine(parseScenario(caseJson)), texts, prefix, files);
  }

  /// As strict as the engine is with `case.json`: no repeated key, and no half
  /// of a surrogate pair, which Flutter cannot draw.
  static Map<String, String> _parseTexts(String json) {
    final texts = jsonDecode(json);
    if (texts is! Map<String, Object?> ||
        texts.values.any((value) => value is! String)) {
      throw const FormatException('a locale file is an object of strings');
    }
    if (findDuplicateKey(json) case final key?) {
      throw FormatException("a locale file has the key '$key' twice");
    }
    bool broken(String text) =>
        text.runes.any((c) => c >= 0xD800 && c <= 0xDFFF);
    for (final MapEntry(:key, :value) in texts.entries) {
      if (broken(key) || broken(value! as String)) {
        throw FormatException(
          'a locale file has half a surrogate pair at the key '
          "'${broken(key) ? '(unreadable)' : key}'",
        );
      }
    }
    return texts.cast<String, String>();
  }

  /// Every case in [assets]: each dependency that has a `case.json`. Throws
  /// [StateError] if two have the same case id: they would share their saves.
  static Future<List<CaseBundle>> loadAll(AssetBundle assets) async {
    final manifest = await AssetManifest.loadFromAssetBundle(assets);
    final files = manifest.listAssets().toSet();
    final root = RegExp(r'^(packages/[^/]+/)case\.json$');
    final prefixes = [for (final file in files) ?root.firstMatch(file)?[1]]
      ..sort();
    final bundles = <CaseBundle>[];
    final ids = <String, String>{};
    for (final prefix in prefixes) {
      final bundle = await _load(assets, prefix, files);
      final id = bundle.scenario.info.id;
      if (ids[id] case final other?) {
        throw StateError(
          'two bundled cases have the id $id: $other and $prefix',
        );
      }
      ids[id] = prefix;
      bundles.add(bundle);
    }
    return bundles;
  }

  static Future<CaseBundle> _load(
    AssetBundle assets,
    String prefix,
    Set<String> files,
  ) async {
    final caseJson = await assets.loadString('${prefix}case.json');
    final locale = parseScenario(caseJson).info.defaultLocale;
    return CaseBundle.parse(
      caseJson: caseJson,
      localeJson: await assets.loadString('${prefix}locales/$locale.json'),
      prefix: prefix,
      files: files,
    );
  }

  final Engine engine;
  final Map<String, String> _texts;
  final String _prefix;
  final Set<String> _files;

  Scenario get scenario => engine.scenario;

  /// The text of [key]. An old history may name a key the package no longer
  /// has; that, and null, give a visible placeholder.
  String text(String? key) => _texts[key] ?? Strings.textUnavailable;

  String characterName(String id) => text(scenario.characters[id]?.nameKey);

  String threadTitle(String id) => text(scenario.threads[id]?.titleKey);

  CaseMedia media(String assetId) {
    final asset = scenario.assets[assetId];
    if (asset == null) return const CaseMedia(alt: Strings.textUnavailable);
    final key = '$_prefix${asset.path}';
    return CaseMedia(
      alt: text(asset.altKey),
      kind: asset.kind,
      assetKey: asset.status != 'planned' && _files.contains(key) ? key : null,
    );
  }
}
