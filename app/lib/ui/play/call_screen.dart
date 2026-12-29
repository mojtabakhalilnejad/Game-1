import 'package:detective_engine/detective_engine.dart';
import 'package:material_ui/material_ui.dart';

import '../components/app_bars.dart';
import '../components/avatar.dart';
import '../content_text.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'case_view.dart';

/// A call. With a [step] it is waiting: it rings, is answered and, when the
/// player ends it, the story goes on. Without, it is read again. There is no
/// sound, so the transcript is the call. Leaving keeps a waiting call waiting.
class CallScreen extends StatefulWidget {
  const CallScreen({
    super.key,
    required this.view,
    required this.callerId,
    required this.transcriptKey,
    this.assetId,
    this.step,
  });

  final CaseView view;
  final String callerId;
  final String transcriptKey;
  final String? assetId;
  final int? step;

  @override
  State<CallScreen> createState() => _CallScreenState();
}

class _CallScreenState extends State<CallScreen> {
  late bool _answered = widget.step == null;

  void _end() {
    if (!isOnTop(context)) return;
    if (widget.step case final step?) {
      widget.view.session.apply(const Continue(), step: step);
    }
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final bundle = widget.view.session.bundle;
    final name = bundle.characterName(widget.callerId);
    return Scaffold(
      appBar: GameAppBar(
        title: _answered ? name : Strings.incomingCall,
        subtitle: _answered ? Strings.callTranscript : null,
      ),
      body: SafeArea(child: _answered ? _transcript() : _ringing(name)),
    );
  }

  Widget _ringing(String name) {
    final bundle = widget.view.session.bundle;
    final role = bundle.scenario.characters[widget.callerId]?.roleKey;
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(Spacing.xl),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          spacing: Spacing.lg,
          children: [
            Transform.scale(scale: 2, child: Avatar(name: name)),
            const SizedBox(height: Spacing.lg),
            Semantics(
              liveRegion: true,
              label: Strings.callFrom(name),
              excludeSemantics: true,
              child: ContentText(name, style: TextStyles.display),
            ),
            if (role != null)
              ContentText(
                bundle.text(role),
                style: const TextStyle(color: AppColors.textMuted),
              ),
            FilledButton.icon(
              onPressed: () => setState(() => _answered = true),
              icon: const Icon(Icons.call),
              label: const Text(Strings.answerCall),
            ),
          ],
        ),
      ),
    );
  }

  Widget _transcript() {
    final bundle = widget.view.session.bundle;
    final asset = widget.assetId;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(
          child: ListView(
            padding: const EdgeInsets.all(Spacing.lg),
            children: [
              if (asset != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: Spacing.md),
                  child: Text(
                    Strings.soundUnavailable,
                    style: TextStyles.small.copyWith(color: AppColors.amber),
                  ),
                ),
              for (final line in bundle.text(widget.transcriptKey).split('\n'))
                Padding(
                  padding: const EdgeInsets.only(bottom: Spacing.md),
                  child: ContentText(line),
                ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.all(Spacing.md),
          child: FilledButton(
            onPressed: _end,
            child: Text(widget.step == null ? Strings.close : Strings.endCall),
          ),
        ),
      ],
    );
  }
}
