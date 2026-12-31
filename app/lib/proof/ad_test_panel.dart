/// The test flavor's door to a real ad, on the home screen. Nothing here opens
/// a case.
library;

import 'package:detective_billing/detective_billing.dart';
import 'package:material_ui/material_ui.dart';

import '../ui/strings.dart';
import '../ui/theme/theme.dart';

class AdTestPanel extends StatefulWidget {
  const AdTestPanel({super.key, required this.ads});

  final RewardedAds ads;

  @override
  State<AdTestPanel> createState() => _AdTestPanelState();
}

class _AdTestPanelState extends State<AdTestPanel> {
  bool _running = false;
  AdResult? _result;

  Future<void> _run() async {
    if (_running) return;
    setState(() {
      _running = true;
      _result = null;
    });
    AdResult result;
    try {
      result = await widget.ads.show();
    } catch (_) {
      result = AdResult.failed;
    }
    if (mounted) {
      setState(() {
        _running = false;
        _result = result;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.all(Spacing.sm),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          spacing: Spacing.sm,
          children: [
            // No button that cannot work.
            if (_result == AdResult.restartNeeded)
              Semantics(
                container: true,
                liveRegion: true,
                child: const Text(Strings.adRestart, style: TextStyles.small),
              )
            else
              OutlinedButton(
                onPressed: _running ? null : _run,
                child: const Text(Strings.adTest),
              ),
            // Read by the emulator script: keep the form.
            if (_result case final result?)
              Semantics(
                container: true,
                liveRegion: true,
                child: Text(
                  'AdResult: ${result.name}',
                  textDirection: TextDirection.ltr,
                  style: TextStyles.small,
                ),
              ),
          ],
        ),
      ),
    );
  }
}
