import 'package:material_ui/material_ui.dart';

import 'chat_screen.dart';
import 'platform_info.dart';
import 'strings.dart';
import 'theme.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, required this.platform});

  final PlatformInfo platform;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  String? _store;
  bool? _linked;
  int? _coldStartMs;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final platform = widget.platform;
    final store = await platform.storeName();
    final linked = await platform.isSdkLinked();
    if (!mounted) return;
    setState(() {
      _store = store;
      _linked = linked;
    });
    // Answered by Android only once the first frame is on screen.
    final coldStartMs = await platform.coldStartMs();
    if (!mounted) return;
    setState(() => _coldStartMs = coldStartMs);
  }

  @override
  Widget build(BuildContext context) {
    final coldStart = _coldStartMs == null
        ? Strings.unavailable
        : '$_coldStartMs ms';
    return Scaffold(
      appBar: AppBar(title: const Text(Strings.appTitle)),
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Text(Strings.store, textAlign: TextAlign.center),
              Text(
                _store ?? Strings.unavailable,
                key: const Key('store-name'),
                textAlign: TextAlign.center,
                style: const TextStyle(
                  fontSize: 32,
                  fontWeight: FontWeight.w700,
                  color: inkAmber,
                ),
              ),
              if (_linked != null)
                Text(
                  _linked! ? Strings.sdkLinked : Strings.sdkNotLinked,
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: inkTurquoise),
                ),
              const SizedBox(height: 24),
              Text(
                '${Strings.coldStart}: $coldStart',
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 24),
              FilledButton(
                onPressed: () => Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => ChatScreen(platform: widget.platform),
                  ),
                ),
                child: const Text(Strings.openChat),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
