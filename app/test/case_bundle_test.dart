import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/session/case_bundle.dart';
import 'package:game_app/ui/strings.dart';

import 'case_support.dart';

/// An app's assets held in memory, with their manifest.
class MapAssetBundle extends CachingAssetBundle {
  MapAssetBundle(this.files);

  final Map<String, String> files;

  @override
  Future<ByteData> load(String key) async {
    if (key == 'AssetManifest.bin') {
      return const StandardMessageCodec().encodeMessage({
        for (final file in files.keys)
          file: [
            {'asset': file},
          ],
      })!;
    }
    return ByteData.sublistView(utf8.encode(files[key]!));
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('the bundled cases are found in the app assets and load', () async {
    final cases = await CaseBundle.loadAll(rootBundle);
    // Case 1 alone here. A private checkout names all its cases
    // (tool/private_cases.py).
    final expected =
        Platform.environment['EXPECTED_CASE_IDS']?.split(',') ??
        [caseBundle().scenario.info.id];
    expect([
      for (final bundle in cases) bundle.scenario.info.id,
    ], unorderedEquals(expected));
    for (final bundle in cases) {
      expect(
        bundle.text(bundle.scenario.info.titleKey),
        isNot(Strings.textUnavailable),
      );
      // Fails when a ready file is absent or its folder is not in the case's
      // pubspec.yaml.
      for (final asset in bundle.scenario.assets.values) {
        expect(
          bundle.media(asset.id).available,
          asset.status != 'planned',
          reason: asset.path,
        );
      }
    }
  });

  test('a missing key or id gives a visible placeholder', () {
    final bundle = caseBundle();
    expect(bundle.text('no.such.key'), Strings.textUnavailable);
    expect(bundle.text(null), Strings.textUnavailable);
    expect(bundle.characterName('nobody'), Strings.textUnavailable);
    expect(bundle.threadTitle('nothing'), Strings.textUnavailable);
    expect(bundle.media('nothing').available, isFalse);
  });

  test('media is available only when ready and bundled', () {
    final planned = caseBundle();
    final asset = planned.scenario.assets.values.first;
    expect(planned.media(asset.id).available, isFalse);
    expect(planned.media(asset.id).alt, planned.text(asset.altKey));

    final json = jsonDecode(caseJson()) as Map<String, Object?>;
    for (final entry in json['assets']! as List<Object?>) {
      (entry! as Map<String, Object?>)['status'] = 'final';
    }
    CaseBundle ready(Set<String> files) => CaseBundle.parse(
      caseJson: jsonEncode(json),
      localeJson: '{}',
      prefix: 'packages/p/',
      files: files,
    );
    expect(ready({}).media(asset.id).available, isFalse);
    expect(
      ready({'packages/p/${asset.path}'}).media(asset.id).assetKey,
      'packages/p/${asset.path}',
    );
  });

  test('two cases with one id are refused', () async {
    final locale = File('$caseDir/locales/fa.json').readAsStringSync();
    final assets = MapAssetBundle({
      for (final name in ['first', 'second']) ...{
        'packages/$name/case.json': caseJson(),
        'packages/$name/locales/fa.json': locale,
      },
    });
    final id = caseBundle().scenario.info.id;
    await expectLater(
      CaseBundle.loadAll(assets),
      throwsA(
        isA<StateError>().having(
          (e) => e.message,
          'message',
          allOf(
            contains(id),
            contains('packages/first/'),
            contains('packages/second/'),
          ),
        ),
      ),
    );
  });

  test('a broken package is refused', () {
    expect(
      () => CaseBundle.parse(caseJson: caseJson(), localeJson: '{"a": 1}'),
      throwsFormatException,
    );
    for (final locale in [
      '{"a": "1", "a": "2"}',
      r'{"a": "\ud800"}',
      r'{"\udc00": "1"}',
    ]) {
      expect(
        () => CaseBundle.parse(caseJson: caseJson(), localeJson: locale),
        throwsFormatException,
        reason: locale,
      );
    }
    expect(() => caseBundle('{}'), throwsA(isA<Exception>()));
  });
}
