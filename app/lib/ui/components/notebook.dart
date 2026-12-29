import 'package:material_ui/material_ui.dart';

import '../content_text.dart';
import '../display_text.dart';
import '../strings.dart';
import '../theme/theme.dart';

/// A line of the notebook. A found clue is a fact: filled, solid edge,
/// turquoise. The player's own conclusion is a suspicion: unfilled, dashed
/// edge, amber. Icon and written heading differ too, so colour is never the
/// only sign.
class NotebookEntry extends StatelessWidget {
  const NotebookEntry.clue({super.key, required this.text, this.source})
    : isClue = true;

  const NotebookEntry.conclusion({super.key, required this.text, this.source})
    : isClue = false;

  final bool isClue;
  final String text;

  /// Where it comes from.
  final String? source;

  @override
  Widget build(BuildContext context) {
    final color = isClue ? AppColors.turquoise : AppColors.amber;
    return MergeSemantics(
      child: CustomPaint(
        foregroundPainter: _EdgePainter(color, dashed: !isClue),
        child: Container(
          padding: const EdgeInsets.all(Spacing.md),
          decoration: BoxDecoration(
            color: isClue ? AppColors.surface : null,
            borderRadius: BorderRadius.circular(Radii.md),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Icon(
                    isClue ? Icons.push_pin : Icons.help_outline,
                    size: 18,
                    color: color,
                  ),
                  const SizedBox(width: Spacing.sm),
                  Expanded(
                    child: Text(
                      isClue ? Strings.clue : Strings.conclusion,
                      style: TextStyles.caption.copyWith(
                        color: color,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: Spacing.xs),
              ContentText(text),
              if (source != null)
                ContentText(
                  source!,
                  style: TextStyles.caption.copyWith(
                    color: AppColors.textMuted,
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _EdgePainter extends CustomPainter {
  const _EdgePainter(this.color, {required this.dashed});

  final Color color;
  final bool dashed;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.5;
    final edge = Path()
      ..addRRect(
        RRect.fromRectAndRadius(
          (Offset.zero & size).deflate(0.75),
          const Radius.circular(Radii.md),
        ),
      );
    if (!dashed) {
      canvas.drawPath(edge, paint);
      return;
    }
    for (final metric in edge.computeMetrics()) {
      for (var at = 0.0; at < metric.length; at += 11) {
        canvas.drawPath(metric.extractPath(at, at + 6), paint);
      }
    }
  }

  @override
  bool shouldRepaint(_EdgePainter old) =>
      old.color != color || old.dashed != dashed;
}

/// One event of the timeline: time, a dot on the line, what and from where.
class TimelineItem extends StatelessWidget {
  const TimelineItem({
    super.key,
    required this.time,
    required this.title,
    this.source,
    this.isFirst = false,
    this.isLast = false,
  });

  final String time;
  final String title;
  final String? source;
  final bool isFirst;
  final bool isLast;

  @override
  Widget build(BuildContext context) {
    Widget line(bool shown) =>
        Container(width: 2, color: shown ? AppColors.outline : null);
    return MergeSemantics(
      child: IntrinsicHeight(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ConstrainedBox(
              constraints: BoxConstraints(
                minWidth: MediaQuery.textScalerOf(context).scale(56),
              ),
              child: Padding(
                padding: const EdgeInsets.only(top: Spacing.sm),
                child: Text(
                  toPersianDigits(time),
                  style: TextStyles.title.copyWith(color: AppColors.amber),
                ),
              ),
            ),
            const SizedBox(width: Spacing.sm),
            Column(
              children: [
                SizedBox(height: 16, child: line(!isFirst)),
                const CircleAvatar(
                  radius: 5,
                  backgroundColor: AppColors.turquoise,
                ),
                Expanded(child: line(!isLast)),
              ],
            ),
            const SizedBox(width: Spacing.md),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: Spacing.sm),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    ContentText(title, style: TextStyles.label),
                    if (source != null)
                      ContentText(
                        source!,
                        style: TextStyles.caption.copyWith(
                          color: AppColors.textMuted,
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
