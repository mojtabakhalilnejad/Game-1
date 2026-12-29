import 'package:material_ui/material_ui.dart';

import 'case_view.dart';

/// For a screen that follows the session and may only move the story while the
/// player is looking at it.
mixin WatchesCase<T extends StatefulWidget> on State<T> {
  CaseView get view;

  /// Called after a frame whenever the session or what is on screen changed.
  void check();

  bool _current = true;
  bool _resumed = true;
  late final AppLifecycleListener _lifecycle;

  /// Nothing covers this screen (no other screen or dialog) and the app is in
  /// front.
  bool get onScreen => _current && _resumed;

  @override
  void initState() {
    super.initState();
    final state = WidgetsBinding.instance.lifecycleState;
    _resumed = state == null || state == AppLifecycleState.resumed;
    _lifecycle = AppLifecycleListener(
      onStateChange: (state) {
        _resumed = state == AppLifecycleState.resumed;
        scheduleCheck();
      },
    );
    view.session.addListener(_changed);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _current = ModalRoute.isCurrentOf(context) ?? true;
    scheduleCheck();
  }

  void _changed() {
    setState(() {});
    scheduleCheck();
  }

  void scheduleCheck() {
    WidgetsBinding.instance
      ..addPostFrameCallback((_) {
        if (mounted) check();
      })
      ..ensureVisualUpdate();
  }

  @override
  void dispose() {
    view.session.removeListener(_changed);
    _lifecycle.dispose();
    super.dispose();
  }
}
