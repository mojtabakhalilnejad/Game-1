import 'package:flutter/services.dart';

import 'benchmark_stats.dart';

/// Full commit SHA of the build, stamped by CI. Empty in a local build.
const gitSha = String.fromEnvironment('GIT_SHA');

class DeviceInfo {
  const DeviceInfo({
    this.model,
    this.androidVersion,
    this.sdkInt,
    this.osBuild,
    this.abi,
    this.isEmulator,
    this.totalMemoryBytes,
  });

  final String? model;
  final String? androidVersion;
  final int? sdkInt;
  final String? osBuild;
  final String? abi;
  final bool? isEmulator;

  /// Usable memory, which is less than the advertised RAM.
  final int? totalMemoryBytes;
}

enum ColdStartStatus { measured, uncertain, notCold }

/// This launch and the recorded attempts of the same commit.
class ColdStartInfo {
  const ColdStartInfo({required this.status, this.ms, this.recent = const []});

  final ColdStartStatus status;

  /// Null only when this launch was not a cold start.
  final int? ms;

  /// Oldest first; includes this launch if it was recorded.
  final List<ColdStartAttempt> recent;
}

/// What the app asks the Android side. A null answer means "not available".
abstract interface class PlatformInfo {
  Future<String?> storeName();
  Future<bool?> isSdkLinked();

  /// Records this launch under [commit] (once) if it was a cold start.
  Future<ColdStartInfo?> coldStart(String commit);
  Future<int?> totalPssKb();
  Future<DeviceInfo> deviceInfo();

  /// Starts noting the display's refresh rate.
  ///
  /// Android is asked, not `View.of(context).display.refreshRate`: in the
  /// pinned engine that value is only resent at start and on a configuration
  /// change, so it can stay at the old rate after a switch such as 90 to 60 Hz.
  Future<void> startRefreshRateWatch();

  /// Stops and returns the rates seen, start first. Empty means unknown.
  Future<List<double>> stopRefreshRateWatch();
}

class ChannelPlatformInfo implements PlatformInfo {
  const ChannelPlatformInfo();

  static const channel = MethodChannel('ir.gameone.game_app/platform');

  Future<T?> _invoke<T>(String method, [Object? arguments]) async {
    try {
      return await channel.invokeMethod<T>(method, arguments);
    } on MissingPluginException {
      return null;
    } on PlatformException {
      return null;
    }
  }

  @override
  Future<String?> storeName() => _invoke<String>('storeName');

  @override
  Future<bool?> isSdkLinked() => _invoke<bool>('isSdkLinked');

  @override
  Future<ColdStartInfo?> coldStart(String commit) async {
    final map = await _invoke<Map<Object?, Object?>>('coldStart', {
      // Without a real SHA nothing is stored.
      'commit': isCommitSha(commit) ? commit : '',
    });
    if (map == null) return null;
    return ColdStartInfo(
      status: ColdStartStatus.values.byName(map['status']! as String),
      ms: map['ms'] as int?,
      recent: [
        for (final entry in map['recent']! as List<Object?>)
          ColdStartAttempt(
            (entry! as Map<Object?, Object?>)['ms']! as int,
            certain: (entry as Map<Object?, Object?>)['certain']! as bool,
          ),
      ],
    );
  }

  @override
  Future<int?> totalPssKb() => _invoke<int>('totalPssKb');

  @override
  Future<DeviceInfo> deviceInfo() async {
    final map = await _invoke<Map<Object?, Object?>>('deviceInfo');
    return DeviceInfo(
      model: map?['model'] as String?,
      androidVersion: map?['androidVersion'] as String?,
      sdkInt: map?['sdkInt'] as int?,
      osBuild: map?['osBuild'] as String?,
      abi: map?['abi'] as String?,
      isEmulator: map?['isEmulator'] as bool?,
      totalMemoryBytes: map?['totalMemoryBytes'] as int?,
    );
  }

  @override
  Future<void> startRefreshRateWatch() =>
      _invoke<void>('startRefreshRateWatch');

  @override
  Future<List<double>> stopRefreshRateWatch() async {
    final list = await _invoke<List<Object?>>('stopRefreshRateWatch');
    final rates = [for (final r in list ?? const []) (r! as num).toDouble()];
    // One unreadable value makes the whole answer unknown.
    return rates.any((r) => !(r > 0 && r.isFinite)) ? const [] : rates;
  }
}
