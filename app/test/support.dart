import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/platform_info.dart';

Future<void> loadVazirmatn() async {
  final loader = FontLoader('Vazirmatn');
  for (final weight in ['Regular', 'Medium', 'Bold']) {
    final bytes = File('assets/fonts/Vazirmatn-$weight.ttf').readAsBytesSync();
    loader.addFont(Future.value(ByteData.sublistView(bytes)));
  }
  await loader.load();
}

void setScreen(WidgetTester tester, double width, {double textScale = 1}) {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = Size(width, 720);
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
}

class FakePlatform implements PlatformInfo {
  const FakePlatform({this.coldStart = 1234});

  final int? coldStart;

  @override
  Future<String?> storeName() async => 'mock';

  @override
  Future<bool?> isSdkLinked() async => false;

  @override
  Future<int?> coldStartMs() async => coldStart;

  @override
  Future<int?> totalPssKb() async => 100000;

  @override
  Future<DeviceInfo> deviceInfo() async => const DeviceInfo(
    model: 'Test Phone',
    androidVersion: '8.1.0 (API 27)',
    osBuild: 'TEST.1',
    totalMemoryBytes: 2000000000,
    refreshRate: 60,
  );
}
