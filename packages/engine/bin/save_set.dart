/// Writes the save set of a case's current version (see
/// `lib/src/save_set.dart`):
///
///     dart run bin/save_set.dart CASE_DIR SAVES_DIR
///
/// writes `SAVES_DIR/<name of CASE_DIR>/<version>.saves.gz`, gzip of one line
/// for each save. It never replaces the set of a version that
/// CASE_DIR/published.json records.
///
/// Exit codes: 0 written, 1 refused, 2 usage or IO problem.
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/src/save_set.dart';

void main(List<String> arguments) {
  exitCode = run(arguments);
}

int run(List<String> arguments) {
  if (arguments.length != 2) {
    stderr.writeln('usage: save_set.dart CASE_DIR SAVES_DIR');
    return 2;
  }
  try {
    final folder = Directory(arguments[0]).absolute.uri.normalizePath();
    final name = folder.pathSegments.lastWhere((part) => part.isNotEmpty);
    final directory = Directory.fromUri(folder).path;
    final scenario = parseScenario(
      File('$directory/case.json').readAsStringSync(),
    );
    final version = scenario.info.version;
    final file = File('${arguments[1]}/$name/$version.saves.gz');
    if (_recorded('$directory/published.json').contains(version)) {
      stderr.writeln(
        'version $version is published: its save set is never written again',
      );
      return 1;
    }
    final set = buildSaveSet(scenario);
    set.impossible.forEach(stdout.writeln);
    if (set.missing.isNotEmpty) {
      set.missing.forEach(stderr.writeln);
      stderr.writeln('nothing written: the set would not cover the case');
      return 1;
    }
    final lines = set.toLines();
    final bytes = GZipCodec(level: ZLibOption.maxLevel).encode(lines);
    // The operating system byte of the header; 255 is "unknown".
    bytes[9] = 255;
    file.parent.createSync(recursive: true);
    file.writeAsBytesSync(bytes);
    stdout.writeln(
      '${file.path}: ${set.saves.length} saves from ${set.states} states, '
      '${bytes.length} bytes (${lines.length} unpacked)',
    );
    return 0;
  } on Exception catch (error) {
    stderr.writeln('error: $error');
    return 2;
  }
}

/// The versions of the register at [path]; none if there is no register.
Set<Object?> _recorded(String path) {
  final file = File(path);
  if (!file.existsSync()) return {};
  return switch (jsonDecode(file.readAsStringSync())) {
    {'versions': final List<Object?> records} => {
      for (final record in records)
        if (record case {'version': final String version}) version,
    },
    _ => throw const FormatException('unreadable published.json'),
  };
}
