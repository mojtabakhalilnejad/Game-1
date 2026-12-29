import 'package:material_ui/material_ui.dart';

import 'tokens.dart';

export 'tokens.dart';

/// The dark theme: one lamp during a blackout.
ThemeData buildInkTheme() {
  const scheme = ColorScheme.dark(
    primary: AppColors.amber,
    onPrimary: AppColors.ink,
    primaryContainer: AppColors.lapis,
    onPrimaryContainer: AppColors.text,
    secondary: AppColors.turquoise,
    onSecondary: AppColors.ink,
    secondaryContainer: AppColors.lapis,
    onSecondaryContainer: AppColors.text,
    surface: AppColors.ink,
    onSurface: AppColors.text,
    onSurfaceVariant: AppColors.textMuted,
    surfaceContainerHigh: AppColors.surface,
    outline: AppColors.outline,
    outlineVariant: AppColors.surface,
    // No red in the palette: errors are told apart by icon and words.
    error: AppColors.amber,
    onError: AppColors.ink,
  );
  const buttonSize = Size(Sizes.touch, Sizes.touch);
  const buttonShape = RoundedRectangleBorder(
    borderRadius: BorderRadius.all(Radius.circular(Radii.md)),
  );
  const buttonPadding = EdgeInsets.symmetric(
    horizontal: Spacing.lg,
    vertical: Spacing.sm,
  );
  const buttonText = TextStyle(
    fontFamily: Fonts.body,
    fontSize: 14,
    height: 1.5,
    fontWeight: FontWeight.w700,
  );
  return ThemeData(
    colorScheme: scheme,
    scaffoldBackgroundColor: AppColors.ink,
    fontFamily: Fonts.body,
    materialTapTargetSize: MaterialTapTargetSize.padded,
    visualDensity: VisualDensity.standard,
    textTheme: const TextTheme(
      headlineMedium: TextStyles.display,
      titleLarge: TextStyles.title,
      titleMedium: TextStyles.label,
      bodyLarge: TextStyles.body,
      bodyMedium: TextStyles.body,
      bodySmall: TextStyles.caption,
      labelLarge: TextStyles.label,
    ),
    appBarTheme: const AppBarTheme(
      backgroundColor: AppColors.ink,
      foregroundColor: AppColors.text,
      toolbarHeight: Sizes.appBar,
      titleTextStyle: TextStyles.title,
      scrolledUnderElevation: 0,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: buttonSize,
        shape: buttonShape,
        padding: buttonPadding,
        textStyle: buttonText,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: buttonSize,
        shape: buttonShape,
        padding: buttonPadding,
        textStyle: buttonText,
        foregroundColor: AppColors.turquoise,
        side: const BorderSide(color: AppColors.outline),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        minimumSize: buttonSize,
        shape: buttonShape,
        padding: buttonPadding,
        textStyle: buttonText,
        foregroundColor: AppColors.turquoise,
      ),
    ),
    dialogTheme: const DialogThemeData(
      backgroundColor: AppColors.surface,
      titleTextStyle: TextStyles.title,
    ),
    inputDecorationTheme: const InputDecorationThemeData(
      border: OutlineInputBorder(),
      enabledBorder: OutlineInputBorder(
        borderSide: BorderSide(color: AppColors.outline),
      ),
      focusedBorder: OutlineInputBorder(
        borderSide: BorderSide(color: AppColors.amber, width: 2),
      ),
    ),
  );
}
