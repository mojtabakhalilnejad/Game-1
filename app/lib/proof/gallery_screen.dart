import 'package:material_ui/material_ui.dart';

import '../ui/strings.dart';
import '../ui/theme/theme.dart';
import 'gallery.dart';

/// The components on a real phone, to try them with TalkBack and large text.
class GalleryScreen extends StatefulWidget {
  const GalleryScreen({super.key});

  @override
  State<GalleryScreen> createState() => _GalleryScreenState();
}

class _GalleryScreenState extends State<GalleryScreen> {
  final _code = TextEditingController();

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text(Strings.gallery)),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(Spacing.sm),
          children: [
            ...chatSamples(),
            ...investigationSamples(_code),
            ...noticeSamples(),
          ],
        ),
      ),
    );
  }
}
