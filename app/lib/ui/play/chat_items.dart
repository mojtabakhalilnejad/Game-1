/// One line of a chat.
library;

import 'package:material_ui/material_ui.dart';

import '../components/chat_parts.dart';
import '../components/message_bubble.dart';
import '../content_text.dart';
import '../session/case_bundle.dart';
import '../session/projection.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'evidence.dart';

class ChatItemView extends StatelessWidget {
  const ChatItemView({
    super.key,
    required this.bundle,
    required this.item,
    required this.onOpenCall,
  });

  final CaseBundle bundle;
  final ChatItem item;
  final ValueChanged<CallItem> onOpenCall;

  @override
  Widget build(BuildContext context) {
    final scenario = bundle.scenario;
    return switch (item) {
      final MessageItem message => MessageBubble(
        sender: bundle.characterName(message.senderId),
        outgoing: message.outgoing,
        child: _content(context, message),
      ),
      final CallItem call => MessageBubble(
        sender: bundle.characterName(call.callerId),
        child: CallContent(
          caller: bundle.characterName(call.callerId),
          onOpen: () => onOpenCall(call),
        ),
      ),
      ChapterItem(:final chapterId) => DateSeparator(
        bundle.text(scenario.chapters[chapterId]?.titleKey),
      ),
      EvidenceItem(:final evidenceId) => ClueLine(
        bundle.text(scenario.evidence[evidenceId]?.titleKey),
      ),
    };
  }

  Widget _content(BuildContext context, MessageItem message) {
    final text = ContentText(bundle.text(message.textKey));
    final id = message.assetId;
    if (id == null) return text;
    final media = bundle.media(id);
    if (media.kind == 'image' && media.assetKey != null) {
      final key = media.assetKey!;
      return ImageContent(
        image: AssetImage(key),
        onOpen: () => openPicture(context, key, media.alt, Strings.kindPhoto),
        description: media.alt,
        caption: bundle.text(message.textKey),
      );
    }
    final image = media.kind == 'image';
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: Spacing.sm,
      children: [
        // No player yet, so a sound is unavailable even when bundled.
        MediaPlaceholder(
          icon: image ? Icons.image_outlined : Icons.volume_off_outlined,
          label: image ? Strings.imageUnavailable : Strings.soundUnavailable,
          alt: media.alt,
        ),
        text,
      ],
    );
  }
}
