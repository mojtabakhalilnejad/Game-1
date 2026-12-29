import 'package:flutter/services.dart';

class DeviceInfo {
  const DeviceInfo({
    this.model,
    this.androidVersion,
    this.osBuild,
    this.totalMemoryBytes,
    this.refreshRate,
  });

  final String? model;
  final String? androidVersion;
  final String? osBuild;
  final int? totalMemoryBytes;
  final double? refreshRate;
}

/// What the app asks the Android side. A null answer means "not available".
abstract interface class PlatformInfo {
  Future<String?> storeName();
  Future<bool?> isSdkLinked();
  Future<int?> coldStartMs();
  Future<int?> totalPssKb();
  Future<DeviceInfo> deviceInfo();
}

class ChannelPlatformInfo implements PlatformInfo {
  const ChannelPlatformInfo();

  static const channel = MethodChannel('ir.gameone.game_app/platform');

  Future<T?> _invoke<T>(String method) async {
    try {
      return await channel.invokeMethod<T>(method);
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
  Future<int?> coldStartMs() => _invoke<int>('coldStartMs');

  @override
  Future<int?> totalPssKb() => _invoke<int>('totalPssKb');

  @override
  Future<DeviceInfo> deviceInfo() async {
    final map = await _invoke<Map<Object?, Object?>>('deviceInfo');
    return DeviceInfo(
      model: map?['model'] as String?,
      androidVersion: map?['androidVersion'] as String?,
      osBuild: map?['osBuild'] as String?,
      totalMemoryBytes: map?['totalMemoryBytes'] as int?,
      refreshRate: (map?['refreshRate'] as num?)?.toDouble(),
    );
  }
}
