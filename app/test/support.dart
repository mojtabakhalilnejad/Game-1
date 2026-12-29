import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/benchmark_stats.dart';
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

const testSha = '0123456789abcdef0123456789abcdef01234567';

/// An eligible phone.
const testDevice = DeviceInfo(
  model: 'Test Phone',
  androidVersion: '8.1.0 (API 27)',
  sdkInt: 27,
  osBuild: 'TEST.1',
  abi: 'armeabi-v7a',
  isEmulator: false,
  totalMemoryBytes: 2000000000,
);

/// [testDevice] with some values changed; passing null means unknown.
DeviceInfo device({
  int? sdkInt = 27,
  String? abi = 'armeabi-v7a',
  bool? isEmulator = false,
  int? totalMemoryBytes = 2000000000,
}) => DeviceInfo(
  sdkInt: sdkInt,
  abi: abi,
  isEmulator: isEmulator,
  totalMemoryBytes: totalMemoryBytes,
);

class FakePlatform implements PlatformInfo {
  const FakePlatform({
    this.coldStartInfo = const ColdStartInfo(
      status: ColdStartStatus.measured,
      ms: 1234,
      recent: [ColdStartAttempt(1500), ColdStartAttempt(1234)],
    ),
    this.refreshRates = const [60, 60],
  });

  final ColdStartInfo? coldStartInfo;
  final List<double> refreshRates;

  @override
  Future<void> startRefreshRateWatch() async {}

  @override
  Future<List<double>> stopRefreshRateWatch() async => refreshRates;

  @override
  Future<String?> storeName() async => 'mock';

  @override
  Future<bool?> isSdkLinked() async => false;

  @override
  Future<ColdStartInfo?> coldStart(String commit) async => coldStartInfo;

  @override
  Future<int?> totalPssKb() async => 100000;

  @override
  Future<DeviceInfo> deviceInfo() async => testDevice;
}
