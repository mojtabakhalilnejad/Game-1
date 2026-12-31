import 'package:material_ui/material_ui.dart';

import '../access/consent_ads.dart';
import '../access/stand_in_ad.dart';
import '../main.dart' show isMockBuild;
import 'persian_material_labels.dart';
import 'strings.dart';
import 'theme/theme.dart';

/// The app shell: theme, right to left, Persian labels.
class GameApp extends StatefulWidget {
  const GameApp({super.key, required this.home});

  final Widget home;

  @override
  State<GameApp> createState() => _GameAppState();
}

class _GameAppState extends State<GameApp> {
  /// One per app: a shared key would carry the screens over to the next one.
  final _navigator = GlobalKey<NavigatorState>();

  @override
  void initState() {
    super.initState();
    if (isMockBuild) StandInAds.navigator = _navigator;
    ConsentAds.navigator = _navigator;
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: Strings.appTitle,
      debugShowCheckedModeBanner: false,
      navigatorKey: _navigator,
      theme: buildInkTheme(),
      localizationsDelegates: const [
        PersianMaterialLabels.delegate,
        PersianWidgetsLabels.delegate,
      ],
      // The whole app is Persian, so it is right-to-left on every device.
      builder: (context, child) =>
          Directionality(textDirection: TextDirection.rtl, child: child!),
      home: widget.home,
    );
  }
}
