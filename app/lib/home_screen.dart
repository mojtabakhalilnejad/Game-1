import 'package:material_ui/material_ui.dart';

import 'benchmark_stats.dart';
import 'chat_screen.dart';
import 'platform_info.dart';
import 'sample_messages.dart';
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
  ColdStartInfo? _coldStart;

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
    final coldStart = await platform.coldStart(gitSha);
    if (!mounted) return;
    setState(() => _coldStart = coldStart);
  }

  @override
  Widget build(BuildContext context) {
    final info = _coldStart;
    final coldStart = switch (info?.status) {
      null => Strings.unavailable,
      ColdStartStatus.notCold => Strings.notColdStart,
      ColdStartStatus.measured => '${info!.ms} ms',
      ColdStartStatus.uncertain => '${info!.ms} ms ${Strings.uncertain}',
    };
    final recorded = toPersianDigits('${info?.recent.length ?? 0}');
    final total = toPersianDigits('${Limits.coldStartRuns}');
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
              Text(
                '${Strings.coldStartsRecorded}: $recorded از $total',
                textAlign: TextAlign.center,
              ),
              Text(
                '${Strings.commit}: ${isCommitSha(gitSha) ? gitSha.substring(0, 7) : Strings.unavailable}',
                textAlign: TextAlign.center,
                style: const TextStyle(fontSize: 12, color: inkTurquoise),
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
