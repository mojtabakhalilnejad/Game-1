import 'package:flutter/services.dart';

/// The same channel as the rest of the Android side.
const _channel = MethodChannel('ir.gameone.game_app/platform');

/// The app's private folder for saves, outside Android's backup. Null if it
/// cannot be had.
Future<String?> saveDirectory() async {
  try {
    return await _channel.invokeMethod<String>('saveDirectory');
  } on MissingPluginException {
    return null;
  } on PlatformException {
    return null;
  }
}
