import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/proof/benchmark_stats.dart';
import 'package:game_app/proof/platform_info.dart';
import 'package:material_ui/material_ui.dart';

/// The bundled fonts and the icon font; tests would otherwise draw boxes.
Future<void> loadFonts() async {
  Future<void> load(String family, List<String> files) {
    final loader = FontLoader(family);
    for (final file in files) {
      final bytes = File('assets/fonts/$file.ttf').readAsBytesSync();
      loader.addFont(Future.value(ByteData.sublistView(bytes)));
    }
    return loader.load();
  }

  await load('Vazirmatn', [
    for (final weight in ['Regular', 'Medium', 'Bold']) 'Vazirmatn-$weight',
  ]);
  await load('Lalezar', ['Lalezar-Regular']);
  await load('Gulzar', ['Gulzar-Regular']);
  final icons = FontLoader('MaterialIcons')
    ..addFont(rootBundle.load('fonts/MaterialIcons-Regular.otf'));
  await icons.load();
}

void setScreen(
  WidgetTester tester,
  double width, {
  double textScale = 1,
  double height = 720,
}) {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = Size(width, height);
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
}

/// Decodes the pictures on screen: a widget test's faked clock never would.
Future<void> loadPictures(WidgetTester tester) async {
  await tester.pump();
  await tester.runAsync(() async {
    for (final element in find.byType(Image).evaluate().toList()) {
      await precacheImage((element.widget as Image).image, element);
    }
  });
  await tester.pump();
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
