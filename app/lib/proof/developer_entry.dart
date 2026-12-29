import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../ui/strings.dart';
import '../ui/theme/theme.dart';
import 'gallery_screen.dart';
import 'platform_info.dart';
import 'proof_screen.dart';

/// Doors to the technology proof and the component gallery, mock flavor only.
class DeveloperEntry extends StatefulWidget {
  const DeveloperEntry({super.key, required this.platform});

  final PlatformInfo platform;

  @override
  State<DeveloperEntry> createState() => _DeveloperEntryState();
}

class _DeveloperEntryState extends State<DeveloperEntry> {
  @override
  void initState() {
    super.initState();
    // Record this cold start now, so the tester need not open anything.
    // Android stores it once per launch.
    unawaited(widget.platform.coldStart(gitSha));
  }

  void _open(Widget screen) =>
      Navigator.of(context)
          .push(MaterialPageRoute<void>(builder: (_) => screen));

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.all(Spacing.sm),
        child: Wrap(
          alignment: WrapAlignment.center,
          spacing: Spacing.sm,
          children: [
            OutlinedButton(
              onPressed: () => _open(ProofScreen(platform: widget.platform)),
              child: const Text(Strings.developerTools),
            ),
            OutlinedButton(
              onPressed: () => _open(const GalleryScreen()),
              child: const Text(Strings.gallery),
            ),
          ],
        ),
      ),
    );
  }
}
