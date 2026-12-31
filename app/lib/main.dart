import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'access/ads.dart';
import 'proof/ad_test_panel.dart';
import 'proof/developer_entry.dart';
import 'proof/platform_info.dart';
import 'startup_log.dart';
import 'ui/case_library.dart';
import 'ui/game_app.dart';
import 'ui/home_screen.dart';

/// Developer tools exist in the mock flavor only. A constant, so the compiler
/// leaves them out of the store builds.
const isMockBuild = appFlavor == 'mock';

/// The flavor that tries the real ad provider. Its test panel is left out of
/// the others the same way.
const isAdTestBuild = appFlavor == 'adtest';

void main() {
  final startup = StartupLog()..mark('main');
  final binding = WidgetsFlutterBinding.ensureInitialized();
  registerFontLicenses();
  startup
    ..mark('runApp')
    ..markFirstFrame(binding.waitUntilFirstFrameRasterized);
  runApp(MainApp(load: startup.timed(loadLibrary)));
}

void registerFontLicenses() {
  LicenseRegistry.addLicense(() async* {
    for (final (name, file) in const [
      ('Vazirmatn', 'OFL.txt'),
      ('Lalezar', 'OFL-Lalezar.txt'),
      ('Gulzar', 'OFL-Gulzar.txt'),
    ]) {
      final text = await rootBundle.loadString('assets/fonts/$file');
      yield LicenseEntryWithLineBreaks([name], text);
    }
  });
}

class MainApp extends StatelessWidget {
  const MainApp({
    super.key,
    this.platform = const ChannelPlatformInfo(),
    this.developerTools = isMockBuild,
    this.adTest = isAdTestBuild,
    this.load = loadLibrary,
  });

  final PlatformInfo platform;
  final bool developerTools;
  final bool adTest;
  final LibraryLoader load;

  @override
  Widget build(BuildContext context) {
    return GameApp(
      home: HomeScreen(
        load: load,
        footer: adTest
            ? AdTestPanel(ads: adTestAds)
            : developerTools
            ? DeveloperEntry(platform: platform)
            : null,
      ),
    );
  }
}
