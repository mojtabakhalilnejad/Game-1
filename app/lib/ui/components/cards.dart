import 'package:material_ui/material_ui.dart';

import '../content_text.dart';
import '../display_text.dart';
import '../strings.dart';
import '../theme/theme.dart';

/// A piece of evidence in a list, also used to pick one in a puzzle.
class EvidenceCard extends StatelessWidget {
  const EvidenceCard({
    super.key,
    required this.title,
    required this.detail,
    required this.icon,
    required this.onTap,
    this.selected,
    this.badge,
    this.detailLines,
  });

  final String title;
  final String detail;
  final IconData icon;
  final VoidCallback onTap;

  /// Null where nothing is picked.
  final bool? selected;

  /// A short mark, such as "new".
  final String? badge;

  /// Cuts a long [detail].
  final int? detailLines;

  @override
  Widget build(BuildContext context) {
    final picked = selected ?? false;
    return MergeSemantics(
      child: Semantics(
        button: true,
        selected: selected,
        child: Material(
          color: AppColors.surface,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(Radii.md),
            side: BorderSide(
              color: picked ? AppColors.amber : AppColors.outline,
              width: picked ? 2 : 1,
            ),
          ),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.all(Spacing.md),
              child: Row(
                children: [
                  Icon(icon, color: AppColors.turquoise),
                  const SizedBox(width: Spacing.md),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        if (badge != null)
                          Text(
                            badge!,
                            style: TextStyles.caption.copyWith(
                              color: AppColors.amber,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ContentText(title, style: TextStyles.label),
                        ContentText(
                          detail,
                          maxLines: detailLines,
                          style: TextStyles.small.copyWith(
                            color: AppColors.textMuted,
                          ),
                        ),
                      ],
                    ),
                  ),
                  if (picked) ...[
                    const SizedBox(width: Spacing.sm),
                    const Icon(
                      Icons.check_circle,
                      color: AppColors.amber,
                      semanticLabel: Strings.selected,
                    ),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// A paper document: heading, plain text and, for old pages, lines in
/// manuscript lettering.
class DocumentCard extends StatelessWidget {
  const DocumentCard({
    super.key,
    required this.title,
    this.manuscript,
    this.body,
    this.footer,
  });

  final String title;
  final String? manuscript;
  final String? body;
  final String? footer;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      container: true,
      explicitChildNodes: true,
      child: Container(
        padding: const EdgeInsets.all(Spacing.xs + 2),
        decoration: BoxDecoration(
          color: AppColors.paper,
          borderRadius: BorderRadius.circular(Radii.sm),
        ),
        child: Container(
          padding: const EdgeInsets.all(Spacing.md),
          decoration: BoxDecoration(
            border: Border.all(color: AppColors.lapis, width: 1.5),
          ),
          child: DefaultTextStyle.merge(
            style: const TextStyle(color: AppColors.ink),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Semantics(
                  header: true,
                  child: ContentText(title, style: TextStyles.label),
                ),
                if (manuscript != null)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: Spacing.sm),
                    child: Text(
                      isolateDigitRuns(manuscript!),
                      textAlign: TextAlign.center,
                      style: TextStyles.manuscript,
                    ),
                  ),
                // Each line takes its own direction.
                if (body != null)
                  for (final line in body!.split('\n'))
                    ContentText(line, style: TextStyles.small),
                if (footer != null)
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: ContentText(
                      footer!,
                      style: TextStyles.caption.copyWith(
                        color: AppColors.lapis,
                      ),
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
