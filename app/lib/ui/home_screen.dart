import 'package:material_ui/material_ui.dart';

import 'components/app_bars.dart';
import 'components/states.dart';
import 'strings.dart';

/// Placeholder until the case list exists.
class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key, this.footer});

  final Widget? footer;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: const GameAppBar(title: Strings.appTitle),
      body: const EmptyState(
        icon: Icons.folder_outlined,
        title: Strings.noCasesTitle,
        message: Strings.noCasesMessage,
      ),
      bottomNavigationBar: footer,
    );
  }
}
