/// Design tokens, from docs/design/visual-direction.md.
library;

import 'package:flutter/painting.dart';

abstract final class AppColors {
  // The documented palette.
  static const ink = Color(0xFF0B171C);
  static const amber = Color(0xFFF2B65C);
  static const turquoise = Color(0xFF7FD0C4);

  /// Only 2.2:1 on [ink]: a fill behind [text], or a line on [paper]. Never
  /// text, an icon or a control's only edge on a dark surface.
  static const lapis = Color(0xFF2F4E8C);

  /// Documents only. Text on it is [ink] or [lapis].
  static const paper = Color(0xFFE4D5B2);

  // Tones of the palette.
  static const text = Color(0xFFECE4D0);
  static const textMuted = Color(0xFFA9B8B8);

  /// Cards and incoming bubbles: [ink] tinted towards turquoise.
  static const surface = Color(0xFF14262C);

  /// Outgoing bubbles: [ink] tinted towards amber.
  static const surfaceWarm = Color(0xFF2A2619);

  /// Edges of controls, at least 3:1 on the dark surfaces.
  static const outline = Color(0xFF5F8A8C);
}

abstract final class Spacing {
  static const xs = 4.0;
  static const sm = 8.0;
  static const md = 12.0;
  static const lg = 16.0;
  static const xl = 24.0;
}

abstract final class Radii {
  static const sm = 8.0;
  static const md = 12.0;
  static const lg = 20.0;
}

abstract final class Sizes {
  /// Smallest touch target.
  static const touch = 48.0;

  /// Tall enough for a title and a subtitle at the 1.34 text scale to which
  /// Material limits app bar text.
  static const appBar = 72.0;
}

abstract final class Motion {
  static const typingCycle = Duration(milliseconds: 1200);
}

abstract final class Fonts {
  static const body = 'Vazirmatn';
  static const title = 'Lalezar';
  static const manuscript = 'Gulzar';
}

abstract final class TextStyles {
  static const display = TextStyle(
    fontFamily: Fonts.title,
    fontSize: 30,
    height: 1.4,
    // Lalezar's own space is so narrow that words run together.
    wordSpacing: 4,
    color: AppColors.text,
  );
  static const title = TextStyle(
    fontFamily: Fonts.title,
    fontSize: 20,
    height: 1.35,
    wordSpacing: 3,
    color: AppColors.text,
  );
  static const body = TextStyle(fontSize: 16, height: 1.6);
  static const label = TextStyle(
    fontSize: 14,
    height: 1.5,
    fontWeight: FontWeight.w700,
  );
  static const small = TextStyle(fontSize: 14, height: 1.5);
  static const caption = TextStyle(fontSize: 12, height: 1.5);

  /// Nastaliq descends far below the line, so it needs a tall one.
  static const manuscript = TextStyle(
    fontFamily: Fonts.manuscript,
    fontSize: 20,
    height: 2.4,
  );
}
