import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../ui/strings.dart';
import '../ui/theme/theme.dart';

class ReportScreen extends StatelessWidget {
  const ReportScreen({
    super.key,
    required this.report,
    this.debugBuild = kDebugMode,
  });

  final String report;
  final bool debugBuild;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text(Strings.reportTitle)),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (debugBuild)
              const Padding(
                padding: EdgeInsets.only(bottom: 12),
                child: Text(
                  Strings.debugWarning,
                  style: TextStyle(
                    color: AppColors.amber,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            FilledButton(
              onPressed: () async {
                final messenger = ScaffoldMessenger.of(context);
                await Clipboard.setData(ClipboardData(text: report));
                messenger.showSnackBar(
                  const SnackBar(content: Text(Strings.copied)),
                );
              },
              child: const Text(Strings.copy),
            ),
            const SizedBox(height: 12),
            SelectableText(
              report,
              textDirection: TextDirection.ltr,
              textAlign: TextAlign.left,
            ),
          ],
        ),
      ),
    );
  }
}
