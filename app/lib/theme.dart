import 'package:material_ui/material_ui.dart';

const Color inkGround = Color(0xFF0B171C);
const Color inkAmber = Color(0xFFF2B65C);
const Color inkTurquoise = Color(0xFF7FD0C4);
const Color inkText = Color(0xFFECE4D0);

/// Bubble fills: the ground slightly tinted towards turquoise and amber.
const Color inkBubbleIn = Color(0xFF14262C);
const Color inkBubbleOut = Color(0xFF2A2619);

ThemeData buildInkTheme() {
  const scheme = ColorScheme.dark(
    primary: inkAmber,
    onPrimary: inkGround,
    secondary: inkTurquoise,
    onSecondary: inkGround,
    surface: inkGround,
    onSurface: inkText,
  );
  return ThemeData(
    colorScheme: scheme,
    scaffoldBackgroundColor: inkGround,
    fontFamily: 'Vazirmatn',
    appBarTheme: const AppBarTheme(
      backgroundColor: inkGround,
      foregroundColor: inkAmber,
    ),
  );
}
