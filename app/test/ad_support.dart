/// A fake native side of the ads channel.
library;

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/access/adivery_ads.dart';

const _codec = StandardMethodCodec();

TestDefaultBinaryMessenger get _messenger =>
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

/// Lets pending microtasks run.
Future<void> pump() => Future<void>.delayed(Duration.zero);

Future<void> pumpUntil(bool Function() done) async {
  for (var i = 0; i < 100 && !done(); i++) {
    await Future<void>.delayed(const Duration(milliseconds: 1));
  }
  expect(done(), isTrue);
}

class FakeNative {
  FakeNative() {
    _messenger.setMockMethodCallHandler(const MethodChannel(adsChannel), (
      call,
    ) {
      _attempt = (call.arguments as Map)['attempt'] as int;
      calls.add('${call.method} $_attempt');
      if (call.method == 'load') _loading = _attempt;
      return answers[call.method]?.call() ?? Future.value(true);
    });
  }

  /// `method attempt`, in order.
  final calls = <String>[];
  final answers = <String, Future<Object?> Function()>{};
  int _attempt = 0;
  int _loading = 0;

  /// Sends an event for the attempt last asked to load.
  /// A `closed` says of an ad with no video, unless [extra] says more.
  Future<void> send(String method, [Map<String, Object?> extra = const {}]) =>
      raw(method, {
        'attempt': _loading,
        if (method == 'closed') ...noVideo,
        ...extra,
      });

  static const noVideo = {'unchecked': false, 'players': 0, 'completed': 0};

  Future<void> raw(String method, Object? arguments) async {
    await _messenger.handlePlatformMessage(
      adsChannel,
      _codec.encodeMethodCall(MethodCall(method, arguments)),
      (_) {},
    );
  }

  void remove() => _messenger.setMockMethodCallHandler(
    const MethodChannel(adsChannel),
    null,
  );
}
