import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:test/test.dart';

import 'save_support.dart';

const how = 'rewarded_ad';

/// Dies at the [dieAt]th change of the disk, leaving half of what that step
/// was writing; every later step fails too.
class Dying extends SaveFileSystem {
  Dying(this.dieAt);
  final int dieAt;
  int steps = 0;

  bool get _dead => ++steps >= dieAt;
  Never _die() => throw const FileSystemException('killed');

  @override
  Future<void> createDirectory(String path) async {
    if (_dead) _die();
    await super.createDirectory(path);
  }

  @override
  Future<void> writeFlushed(String path, List<int> bytes) async {
    if (_dead) {
      if (steps == dieAt) {
        await super.writeFlushed(path, bytes.sublist(0, bytes.length ~/ 2));
      }
      _die();
    }
    await super.writeFlushed(path, bytes);
  }

  @override
  Future<void> rename(String from, String to) async {
    if (_dead) _die();
    await super.rename(from, to);
  }

  @override
  Future<void> delete(String path) async {
    if (_dead) _die();
    await super.delete(path);
  }
}

class Unreadable extends SaveFileSystem {
  @override
  Future<List<int>?> read(String path) async =>
      throw const FileSystemException('no');

  @override
  Future<List<String>> list(String path) async =>
      throw const FileSystemException('no');
}

void main() {
  late Directory directory;
  late String root;

  setUp(() {
    directory = Directory.systemTemp.createTempSync('unlocks');
    root = directory.path;
  });
  tearDown(() => directory.deleteSync(recursive: true));

  UnlockFiles open([SaveFileSystem files = const SaveFileSystem()]) =>
      UnlockFiles(SaveFiles(root, files: files));
  File file(String name) => File('$root/$name');
  List<String> names() =>
      [for (final e in directory.listSync()) e.uri.pathSegments.last]..sort();

  Future<Map<String, String>> stored() async => (await open().read()).unlocked;

  test('nothing is unlocked at first', () async {
    final view = await open().read();
    expect(view.unlocked, isEmpty);
    expect(view.problem, isNull);
    expect(view.lost, isFalse);
    expect(names(), isEmpty);
  });

  test('an unlock is stored once, with its method and no more', () async {
    final unlocks = open();
    expect(await unlocks.unlock('case_a', how: how), isTrue);
    final bytes = file('unlocks.json').readAsBytesSync();
    expect(await unlocks.unlock('case_a', how: how), isTrue);
    expect(file('unlocks.json').readAsBytesSync(), bytes);
    expect(names(), ['unlocks.json']);
    expect(await stored(), {'case_a': how});
    expect(bodyOf(bytes).keys, ['format', 'unlocked']);
  });

  test('concurrent unlocks are all kept', () async {
    final unlocks = open();
    await Future.wait([
      for (final id in ['case_a', 'case_b', 'case_a', 'case_c'])
        unlocks.unlock(id, how: how),
    ]);
    expect((await stored()).keys, ['case_a', 'case_b', 'case_c']);
  });

  test('a bad id or method is a programming error', () async {
    await expectLater(open().unlock('../x', how: how), throwsArgumentError);
    await expectLater(open().unlock('case_a', how: ''), throwsArgumentError);
    await expectLater(
      open().unlock('case_a', how: 'purchase'),
      throwsArgumentError,
    );
  });

  test('a damaged main file falls back to the backup and is kept', () async {
    await open().unlock('case_a', how: how);
    await open().unlock('case_b', how: how);
    file('unlocks.json').writeAsStringSync('junk');
    expect(await stored(), {'case_a': how});
    expect(await open().unlock('case_c', how: how), isTrue);
    expect((await stored()).keys, ['case_a', 'case_c']);
    expect(file('unlocks.kept-1.json').readAsStringSync(), 'junk');
  });

  test('with both copies damaged it starts again and keeps them', () async {
    file('unlocks.json').writeAsStringSync('junk');
    file('unlocks.backup.json').writeAsStringSync('more junk');
    final view = await open().read();
    expect(view.unlocked, isEmpty);
    expect(view.problem, isNull);
    expect(view.lost, isTrue);
    expect(await open().unlock('case_a', how: how), isTrue);
    expect(await stored(), {'case_a': how});
    expect(names(), [
      'unlocks.json',
      'unlocks.kept-1.json',
      'unlocks.kept-2.json',
    ]);
  });

  List<int> unlocksFile(Map<String, Object?> unlocked) =>
      sign({'format': 1, 'unlocked': unlocked});

  /// [text] as a file whose checksum fits it, which [sign] cannot make for a
  /// repeated key.
  List<int> signedText(String text) {
    final body = jsonDecode(text) as Map<String, Object?>;
    final crc = (jsonDecode(utf8.decode(sign(body))) as Map)['crc32'];
    return utf8.encode(
      '${text.substring(0, text.length - 1)},"crc32":${jsonEncode(crc)}}',
    );
  }

  // Each also has a good entry, which must not survive the bad one.
  final bad = <String, List<int>>{
    for (final (name, id) in [
      ('an empty id', ''),
      ('a one-letter id', 'a'),
      ('a path as id', '../case_a'),
      ('a capital id', 'Case_a'),
      ('a hyphen id', 'case-a'),
      ('an id starting with a digit', '1case'),
      ('an id ending in a newline', 'case_b\n'),
      ('an id too long', 'a' * 65),
    ])
      name: unlocksFile({'case_a': how, id: how}),
    for (final (name, method) in <(String, Object?)>[
      ('an unknown method', 'purchase'),
      ('an empty method', ''),
      ('a number as method', 3),
      ('a null method', null),
      ('a bool method', true),
      ('a list method', [how]),
      ('an object method', {'how': how}),
    ])
      name: unlocksFile({'case_a': how, 'case_b': method}),
    'no format': sign({
      'unlocked': {'case_a': how},
    }),
    'no unlocked': sign({'format': 1}),
    'an extra field': sign({
      'format': 1,
      'unlocked': {'case_a': how},
      'name': 'x',
    }),
    for (final (name, format) in <(String, Object?)>[
      ('format 0', 0),
      ('format as text', '1'),
      ('format as a fraction', 1.0),
    ])
      name: sign({
        'format': format,
        'unlocked': {'case_a': how},
      }),
    'unlocked as a list': sign({
      'format': 1,
      'unlocked': ['case_a'],
    }),
    'a repeated id': signedText(
      '{"format":1,"unlocked":{"case_a":"$how","case_a":"$how"}}',
    ),
    'a repeated field': signedText(
      '{"format":1,"unlocked":{},"unlocked":{"case_a":"$how"}}',
    ),
  };

  for (final MapEntry(key: name, value: bytes) in bad.entries) {
    test('$name is damage, and unlocks nothing', () async {
      file('unlocks.json').writeAsBytesSync(bytes);
      final view = await open().read();
      expect(view.unlocked, isEmpty);
      expect(view.problem, isNull);
      expect(view.lost, isTrue);
      expect(await open().unlock('case_c', how: how), isTrue);
      expect(await stored(), {'case_c': how});
      expect(file('unlocks.kept-1.json').readAsBytesSync(), bytes);
    });

    test('$name in the main file: the backup is used', () async {
      file('unlocks.json').writeAsBytesSync(bytes);
      file('unlocks.backup.json')
          .writeAsBytesSync(unlocksFile({'case_d': how}));
      final view = await open().read();
      expect(view.unlocked, {'case_d': how});
      expect(view.lost, isFalse);
      expect(await open().unlock('case_c', how: how), isTrue);
      expect((await stored()).keys, ['case_d', 'case_c']);
      expect(file('unlocks.kept-1.json').readAsBytesSync(), bytes);
    });
  }

  for (final name in ['unlocks.json', 'unlocks.backup.json']) {
    test('a newer $name is not read or overwritten', () async {
      await open().unlock('case_a', how: how);
      await open().unlock('case_b', how: how);
      final newer = sign({'format': 2, 'something': 'else'});
      file(name).writeAsBytesSync(newer);
      final before = names();
      final view = await open().read();
      expect(view.problem, SaveProblem.newerSaveFormat);
      expect(view.unlocked, isEmpty);
      expect(await open().unlock('case_c', how: how), isFalse);
      expect(file(name).readAsBytesSync(), newer);
      expect(names(), before);
    });
  }

  test('an unreadable file is reported and left alone', () async {
    final unlocks = open(Unreadable());
    expect((await unlocks.read()).problem, SaveProblem.readFailed);
    expect(await unlocks.unlock('case_a', how: how), isFalse);
    expect(names(), isEmpty);
  });

  test('a kill at any write step keeps the earlier unlocks', () async {
    for (final damaged in [false, true]) {
      for (var step = 1; ; step++) {
        for (final e in directory.listSync()) {
          e.deleteSync(recursive: true);
        }
        await open().unlock('case_a', how: how);
        await open().unlock('case_b', how: how);
        if (damaged) file('unlocks.backup.json').writeAsStringSync('junk');
        final files = Dying(step);
        final done = await open(files).unlock('case_c', how: how);
        final reason = 'step $step, damaged $damaged';
        final after = await stored();
        expect(after.keys, containsAll(['case_a']), reason: reason);
        // The newest earlier unlock is in the main file or the backup.
        expect(after.keys, containsAll(['case_b']), reason: reason);
        expect(await open().unlock('case_c', how: how), isTrue);
        expect((await stored()).length, 3, reason: reason);
        if (done) break;
        expect(step, lessThan(20));
      }
    }
  });

  test('a case with any save file is found, damaged or not', () async {
    final saves = SaveFiles(root);
    expect(await saves.hasSave('case_a'), isFalse);
    Directory('$root/case_a').createSync();
    file('case_a/save.tmp').writeAsStringSync('half');
    expect(await saves.hasSave('case_a'), isFalse);
    for (final name in ['save.json', 'save.backup.json', 'save.kept-2.json']) {
      file('case_a/$name').writeAsStringSync('junk');
      expect(await saves.hasSave('case_a'), isTrue, reason: name);
      file('case_a/$name').deleteSync();
    }
    expect(await saves.hasSave('case_b'), isFalse);
    expect(
      await SaveFiles(root, files: Unreadable()).hasSave('case_a'),
      isNull,
    );
  });

  test('deleting the profile keeps the unlocks', () async {
    await open().unlock('case_a', how: how);
    var id = 0;
    final profile = ProfileFiles(
      SaveFiles(root),
      newId: () => 'player-${++id}',
      now: () => 'now',
    );
    await profile.setNickname('name', (s) => s.length);
    expect(await profile.delete(), isTrue);
    expect(await stored(), {'case_a': how});
  });
}
