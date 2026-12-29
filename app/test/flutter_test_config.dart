import 'dart:async';

import 'package:flutter_test/flutter_test.dart';

/// Widget tests have their own limit, ten minutes, which `dart_test.yaml` does
/// not change. A hang must fail soon.
Future<void> testExecutable(FutureOr<void> Function() testMain) async {
  final binding = TestWidgetsFlutterBinding.ensureInitialized();
  if (binding is AutomatedTestWidgetsFlutterBinding) {
    binding.defaultTestTimeout = const Timeout(Duration(minutes: 2));
  }
  await testMain();
}
