import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/theme/theme.dart';
import 'package:material_ui/material_ui.dart';

/// WCAG 2 contrast ratio.
double contrast(Color a, Color b) {
  final x = a.computeLuminance();
  final y = b.computeLuminance();
  return (max(x, y) + 0.05) / (min(x, y) + 0.05);
}

const _dark = [AppColors.ink, AppColors.surface, AppColors.surfaceWarm];

void main() {
  test('text colours reach 4.5:1 where they are used', () {
    final pairs = [
      for (final ground in _dark)
        for (final text in [
          AppColors.text,
          AppColors.textMuted,
          AppColors.amber,
          AppColors.turquoise,
        ])
          (text, ground),
      // Filled buttons, badges, avatars, selected navigation.
      (AppColors.ink, AppColors.amber),
      (AppColors.text, AppColors.lapis),
      // Documents.
      (AppColors.ink, AppColors.paper),
      (AppColors.lapis, AppColors.paper),
    ];
    for (final (text, ground) in pairs) {
      expect(
        contrast(text, ground),
        greaterThanOrEqualTo(4.5),
        reason: '$text on $ground',
      );
    }
  });

  test('control edges and icons reach 3:1', () {
    for (final ground in _dark) {
      for (final color in [
        AppColors.outline,
        AppColors.amber,
        AppColors.turquoise,
      ]) {
        expect(
          contrast(color, ground),
          greaterThanOrEqualTo(3),
          reason: '$color on $ground',
        );
      }
    }
  });

  test('why lapis, turquoise and amber are restricted', () {
    expect(contrast(AppColors.lapis, AppColors.ink), lessThan(3));
    expect(contrast(AppColors.turquoise, AppColors.paper), lessThan(3));
    expect(contrast(AppColors.amber, AppColors.paper), lessThan(3));
  });
}
