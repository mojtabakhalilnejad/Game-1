import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// The rule of CLAUDE.md: no case id, name or story text in app code.
void main() {
  test('app/lib holds no case ids or names', () {
    final words = <String>{};
    for (final directory in Directory(
      '../scenarios',
    ).listSync().whereType<Directory>()) {
      final json = jsonDecode(
        File('${directory.path}/case.json').readAsStringSync(),
      ) as Map<String, Object?>;
      final info = json['case']! as Map<String, Object?>;
      final locale = jsonDecode(
        File('${directory.path}/locales/${info['default_locale']}.json')
            .readAsStringSync(),
      ) as Map<String, Object?>;

      // The player is "you", not a character of one case.
      final player = [
        for (final c in json['characters']! as List<Object?>)
          if ((c! as Map<String, Object?>)['is_player'] == true)
            (c as Map<String, Object?>)['id'],
      ];

      void collect(Object? value) {
        if (value is List) value.forEach(collect);
        if (value is! Map) return;
        if (value['id'] case final String id when !player.contains(id)) {
          words.add(id);
        }
        value.values.forEach(collect);
      }

      collect(json);
      words.add(directory.uri.pathSegments.lastWhere((s) => s.isNotEmpty));
      words.add(locale[info['title_key']]! as String);
      for (final c in json['characters']! as List<Object?>) {
        final character = c! as Map<String, Object?>;
        if (player.contains(character['id'])) continue;
        final name = locale[character['name_key']]! as String;
        // Each part of a name, but not a form of address.
        words.addAll([
          name,
          ...name.split(' ').where((part) => part != 'آقای'),
        ]);
      }
    }
    expect(words.length, greaterThan(50));

    // A whole word: no letter, digit or underscore on either side.
    const edge = r'[\p{L}\p{N}_]';
    final pattern = RegExp(
      '(?<!$edge)(?:${words.map(RegExp.escape).join('|')})(?!$edge)',
      unicode: true,
    );
    final found = [
      for (final file in Directory(
        'lib',
      ).listSync(recursive: true).whereType<File>())
        if (file.path.endsWith('.dart'))
          for (final match in pattern.allMatches(file.readAsStringSync()))
            '${file.path}: ${match[0]}',
    ];
    expect(found, isEmpty);
  });
}
