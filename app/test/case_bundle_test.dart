import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/session/case_bundle.dart';
import 'package:game_app/ui/strings.dart';

import 'case_support.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('the bundled case is found in the app assets and loads', () async {
    final cases = await CaseBundle.loadAll(rootBundle);
    final bundle = cases.single;
    final onDisk = caseBundle();
    expect(bundle.scenario.info.id, onDisk.scenario.info.id);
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

  test('a broken package is refused', () {
    expect(
      () => CaseBundle.parse(caseJson: caseJson(), localeJson: '{"a": 1}'),
      throwsFormatException,
    );
    expect(() => caseBundle('{}'), throwsA(isA<Exception>()));
  });
}
