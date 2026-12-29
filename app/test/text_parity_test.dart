/// The bytes of `text_packages.json`, loaded as the app loads a bundled case.
/// The validator's side is in tools/validator/tests/test_parity.py.
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/session/case_bundle.dart';

const _fixtures = '../packages/engine/test/fixtures';

class _BytesBundle extends CachingAssetBundle {
  _BytesBundle(this.files);

  final Map<String, List<int>> files;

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
    return ByteData.sublistView(Uint8List.fromList(files[key]!));
  }
}

int _find(List<int> data, List<int> part) {
  for (var i = 0; i + part.length <= data.length; i++) {
    var j = 0;
    while (j < part.length && data[i + j] == part[j]) {
      j++;
    }
    if (j == part.length) return i;
  }
  return -1;
}

List<int> _fromHex(String hex) => [
  for (var i = 0; i < hex.length; i += 2)
    int.parse(hex.substring(i, i + 2), radix: 16),
];

/// As `SharedTextTest.files` in Python.
List<int> _damage(List<int> data, Map<String, Object?> item) {
  var result = data;
  if (item['at'] case final String text) {
    final at = utf8.encode(text);
    final start = _find(result, at);
    expect(start, isNonNegative, reason: text);
    result = [
      ...result.take(start),
      ..._fromHex(item['put']! as String),
      ...result.skip(start + at.length),
    ];
  }
  if (item['utf16'] case final String order) {
    final little = order == 'le';
    result = [
      ...little ? [0xFF, 0xFE] : [0xFE, 0xFF],
      for (final unit in utf8.decode(result).codeUnits)
        ...little ? [unit & 0xFF, unit >> 8] : [unit >> 8, unit & 0xFF],
    ];
  }
  return [..._fromHex(item['prefix'] as String? ?? ''), ...result];
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final shared = jsonDecode(
    File('$_fixtures/text_packages.json').readAsStringSync(),
  ) as Map<String, Object?>;

  for (final item
      in (shared['cases']! as List<Object?>).cast<Map<String, Object?>>()) {
    test('${item['name']}', () async {
      final files = {
        'case': File('$_fixtures/${shared['base']}').readAsBytesSync().toList(),
        'locale': utf8.encode(shared['locale']! as String).toList(),
      };
      final file = item['file']! as String;
      files[file] = _damage(files[file]!, item);
      final load = CaseBundle.loadAll(
        _BytesBundle({
          'packages/p/case.json': files['case']!,
          'packages/p/locales/fa.json': files['locale']!,
        }),
      );
      if (item['app'] == 'refused') {
        await expectLater(load, throwsA(isA<Exception>()));
        return;
      }
      final bundle = (await load).single;
      if (item['title'] case final String title) {
        expect(bundle.text(bundle.scenario.info.titleKey), title);
      }
    });
  }
}
