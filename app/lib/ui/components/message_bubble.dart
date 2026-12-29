import 'package:material_ui/material_ui.dart';

import '../content_text.dart';
import '../display_text.dart';
import '../strings.dart';
import '../theme/theme.dart';

/// Frame of a chat message. Incoming messages sit at the start edge (right),
/// the player's at the end edge (left); the squared corner points the same way.
///
/// [child] is one of [ContentText], [ImageContent], [VoiceContent] or
/// [CallContent].
class MessageBubble extends StatelessWidget {
  const MessageBubble({
    super.key,
    required this.sender,
    this.time,
    required this.child,
    this.outgoing = false,
  });

  /// Read by a screen reader before the message. Ignored for [outgoing].
  final String sender;

  /// Null where the case gives no time.
  final String? time;
  final Widget child;
  final bool outgoing;

  @override
  Widget build(BuildContext context) {
    const round = Radius.circular(Radii.md);
    const square = Radius.circular(Radii.sm / 4);
    final side = outgoing
        ? AlignmentDirectional.centerEnd
        : AlignmentDirectional.centerStart;
    return Align(
      alignment: side,
      child: FractionallySizedBox(
        widthFactor: 0.85,
        child: Align(
          alignment: side,
          child: Semantics(
            container: true,
            explicitChildNodes: true,
            label: outgoing ? Strings.you : sender,
            child: Container(
              margin: const EdgeInsets.symmetric(
                horizontal: Spacing.md,
                vertical: Spacing.xs,
              ),
              padding: const EdgeInsets.symmetric(
                horizontal: Spacing.md,
                vertical: Spacing.sm,
              ),
              decoration: BoxDecoration(
                color: outgoing ? AppColors.surfaceWarm : AppColors.surface,
                borderRadius: BorderRadiusDirectional.only(
                  topStart: outgoing ? round : square,
                  topEnd: outgoing ? square : round,
                  bottomStart: round,
                  bottomEnd: round,
                ),
              ),
              // Shrink to the widest part, so the time sits at its end.
              child: IntrinsicWidth(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    child,
                    if (time != null)
                      Align(
                        alignment: AlignmentDirectional.centerEnd,
                        child: Text(
                          toPersianDigits(time!),
                          style: TextStyles.caption.copyWith(
                            color: AppColors.textMuted,
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// A picture with an optional caption. The caller supplies the picture.
class ImageContent extends StatelessWidget {
  const ImageContent({
    super.key,
    required this.image,
    required this.description,
    this.caption,
    this.onOpen,
  });

  final ImageProvider image;

  /// What a screen reader says for the picture.
  final String description;
  final String? caption;
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          image: true,
          button: onOpen != null,
          label: description,
          child: GestureDetector(
            onTap: onOpen,
            child: ClipRRect(
              borderRadius: BorderRadius.circular(Radii.sm),
              // Not AspectRatio: it cannot answer the bubble's width query.
              child: SizedBox(
                width: 240,
                height: 160,
                child: Image(image: image, fit: BoxFit.cover),
              ),
            ),
          ),
        ),
        if (caption != null) ...[
          const SizedBox(height: Spacing.sm),
          ContentText(caption!),
        ],
      ],
    );
  }
}

/// Stands where a picture or a sound will be: says that it is missing and
/// what it is.
class MediaPlaceholder extends StatelessWidget {
  const MediaPlaceholder({
    super.key,
    required this.icon,
    required this.label,
    required this.alt,
  });

  final IconData icon;
  final String label;
  final String alt;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 240,
      padding: const EdgeInsets.all(Spacing.md),
      decoration: BoxDecoration(
        border: Border.all(color: AppColors.outline),
        borderRadius: BorderRadius.circular(Radii.sm),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: Spacing.sm,
        children: [
          Icon(icon, size: 32, color: AppColors.textMuted),
          Text(
            label,
            textAlign: TextAlign.center,
            style: TextStyles.caption.copyWith(color: AppColors.amber),
          ),
          ContentText(
            alt,
            style: TextStyles.small.copyWith(color: AppColors.textMuted),
          ),
        ],
      ),
    );
  }
}

/// Play button, progress and length. Progress runs left to right in every
/// language, like other media players.
class VoiceContent extends StatelessWidget {
  const VoiceContent({
    super.key,
    required this.duration,
    required this.progress,
    required this.playing,
    required this.onToggle,
  });

  final Duration duration;

  /// From 0 to 1.
  final double progress;
  final bool playing;
  final VoidCallback onToggle;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 240,
      child: Row(
        children: [
          IconButton.filled(
            tooltip: playing ? Strings.pauseVoice : Strings.playVoice,
            onPressed: onToggle,
            icon: Icon(playing ? Icons.pause : Icons.play_arrow),
          ),
          const SizedBox(width: Spacing.sm),
          Expanded(
            child: Directionality(
              textDirection: TextDirection.ltr,
              child: ExcludeSemantics(
                child: LinearProgressIndicator(
                  value: progress,
                  minHeight: 4,
                  color: AppColors.turquoise,
                  backgroundColor: AppColors.outline,
                ),
              ),
            ),
          ),
          const SizedBox(width: Spacing.sm),
          Text(
            formatDuration(duration),
            semanticsLabel:
                '${Strings.voiceMessage} ${formatDuration(duration)}',
            style: TextStyles.caption,
          ),
        ],
      ),
    );
  }
}

String formatDuration(Duration d) => toPersianDigits(
  '${d.inMinutes}:${(d.inSeconds % 60).toString().padLeft(2, '0')}',
);

/// A call in the chat history. Tapping opens what was said.
class CallContent extends StatelessWidget {
  const CallContent({
    super.key,
    this.missed = false,
    this.duration,
    this.onOpen,
  });

  final bool missed;
  final Duration? duration;
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context) {
    final label = missed ? Strings.missedCall : Strings.call;
    return MergeSemantics(
      child: Semantics(
        button: onOpen != null,
        child: InkWell(
          onTap: onOpen,
          child: ConstrainedBox(
            constraints: const BoxConstraints(
              minHeight: Sizes.touch,
              minWidth: 160,
            ),
            child: Row(
              children: [
                Icon(
                  missed ? Icons.phone_missed : Icons.call,
                  color: missed ? AppColors.amber : AppColors.turquoise,
                ),
                const SizedBox(width: Spacing.sm),
                Flexible(
                  child: Text(
                    duration == null
                        ? label
                        : '$label · ${formatDuration(duration!)}',
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
