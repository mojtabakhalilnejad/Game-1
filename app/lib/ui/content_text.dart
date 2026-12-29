import 'package:material_ui/material_ui.dart';

import 'display_text.dart';

/// Authored text (a message, a name, a document): mixed Persian and Latin.
///
/// The paragraph runs in the direction of its first letter and stays aligned
/// to the screen's start edge. The text itself is not changed.
class ContentText extends StatelessWidget {
  const ContentText(this.text, {super.key, this.style, this.maxLines});

  final String text;
  final TextStyle? style;
  final int? maxLines;

  @override
  Widget build(BuildContext context) {
    final rtl = Directionality.of(context) == TextDirection.rtl;
    return Text(
      isolateDigitRuns(text),
      style: style,
      maxLines: maxLines,
      overflow: maxLines == null ? null : TextOverflow.ellipsis,
      textDirection: startsLeftToRight(text)
          ? TextDirection.ltr
          : TextDirection.rtl,
      textAlign: rtl ? TextAlign.right : TextAlign.left,
    );
  }
}
