import 'package:material_ui/material_ui.dart';

import '../content_text.dart';
import '../display_text.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'avatar.dart';

class ChatListRow extends StatelessWidget {
  const ChatListRow({
    super.key,
    required this.name,
    required this.preview,
    required this.onTap,
    this.time,
    this.lastSeen,
    this.unread = 0,
    this.waiting = false,
  });

  final String name;
  final String preview;
  final VoidCallback onTap;

  /// Clock time of the last message.
  final String? time;

  /// Clock time or date for the "last seen" line.
  final String? lastSeen;
  final int unread;

  /// The story goes on here when the player answers or reads on.
  final bool waiting;

  @override
  Widget build(BuildContext context) {
    const muted = TextStyle(color: AppColors.textMuted);
    return MergeSemantics(
      child: Semantics(
        button: true,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(
              horizontal: Spacing.lg,
              vertical: Spacing.sm,
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Avatar(name: name),
                const SizedBox(width: Spacing.md),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: ContentText(
                              name,
                              maxLines: 1,
                              style: TextStyles.label,
                            ),
                          ),
                          if (time != null)
                            Text(
                              toPersianDigits(time!),
                              style: TextStyles.caption.merge(muted),
                            ),
                        ],
                      ),
                      if (lastSeen != null)
                        Text(
                          Strings.lastSeen(lastSeen!),
                          style: TextStyles.caption.merge(muted),
                        ),
                      if (waiting)
                        Text(
                          Strings.waitingForYou,
                          style: TextStyles.caption.copyWith(
                            color: AppColors.turquoise,
                          ),
                        ),
                      Row(
                        children: [
                          Expanded(
                            child: ContentText(
                              preview,
                              maxLines: 1,
                              style: TextStyles.small.merge(muted),
                            ),
                          ),
                          if (unread > 0) ...[
                            const SizedBox(width: Spacing.sm),
                            _UnreadCount(unread),
                          ],
                        ],
                      ),
                    ],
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

class _UnreadCount extends StatelessWidget {
  const _UnreadCount(this.count);

  final int count;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: Strings.unread(count),
      excludeSemantics: true,
      child: Container(
        constraints: const BoxConstraints(minWidth: 24),
        padding: const EdgeInsets.symmetric(horizontal: Spacing.sm),
        decoration: const ShapeDecoration(
          color: AppColors.amber,
          shape: StadiumBorder(),
        ),
        child: Text(
          toPersianDigits('$count'),
          textAlign: TextAlign.center,
          style: TextStyles.caption.copyWith(
            color: AppColors.ink,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
    );
  }
}
