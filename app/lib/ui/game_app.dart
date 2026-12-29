import 'package:material_ui/material_ui.dart';

import 'persian_material_labels.dart';
import 'strings.dart';
import 'theme/theme.dart';

/// The app shell: theme, right to left, Persian labels.
class GameApp extends StatelessWidget {
  const GameApp({super.key, required this.home});

  final Widget home;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: Strings.appTitle,
      debugShowCheckedModeBanner: false,
      theme: buildInkTheme(),
      localizationsDelegates: const [
        PersianMaterialLabels.delegate,
        PersianWidgetsLabels.delegate,
      ],
      // The whole app is Persian, so it is right-to-left on every device.
      builder: (context, child) =>
          Directionality(textDirection: TextDirection.rtl, child: child!),
      home: home,
    );
  }
}
