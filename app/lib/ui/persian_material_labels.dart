import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import 'display_text.dart';
import 'strings.dart';

/// Persian for the few words Material widgets say by themselves, mostly to a
/// screen reader.
class PersianMaterialLabels extends DefaultMaterialLocalizations {
  const PersianMaterialLabels();

  static const delegate = _Delegate();

  @override
  String get backButtonTooltip => Strings.back;

  @override
  String get closeButtonTooltip => Strings.close;

  @override
  String get closeButtonLabel => Strings.close;

  @override
  String get modalBarrierDismissLabel => Strings.close;

  @override
  String get alertDialogLabel => 'هشدار';

  @override
  String get dialogLabel => 'پنجره';

  @override
  String get copyButtonLabel => 'کپی';

  @override
  String get cutButtonLabel => 'برش';

  @override
  String get pasteButtonLabel => 'جای‌گذاری';

  @override
  String get selectAllButtonLabel => 'انتخاب همه';

  @override
  String tabLabel({required int tabIndex, required int tabCount}) =>
      toPersianDigits('زبانهٔ $tabIndex از $tabCount');
}

/// The actions a screen reader offers on a list that can be reordered.
class PersianWidgetsLabels extends DefaultWidgetsLocalizations {
  const PersianWidgetsLabels();

  static const delegate = _WidgetsDelegate();

  @override
  TextDirection get textDirection => TextDirection.rtl;

  @override
  String get reorderItemUp => Strings.moveUp;

  @override
  String get reorderItemDown => Strings.moveDown;

  @override
  String get reorderItemLeft => Strings.moveDown;

  @override
  String get reorderItemRight => Strings.moveUp;

  @override
  String get reorderItemToStart => Strings.moveToStart;

  @override
  String get reorderItemToEnd => Strings.moveToEnd;
}

class _WidgetsDelegate extends LocalizationsDelegate<WidgetsLocalizations> {
  const _WidgetsDelegate();

  @override
  bool isSupported(Locale locale) => true;

  @override
  Future<WidgetsLocalizations> load(Locale locale) =>
      SynchronousFuture(const PersianWidgetsLabels());

  @override
  bool shouldReload(_WidgetsDelegate old) => false;
}

class _Delegate extends LocalizationsDelegate<MaterialLocalizations> {
  const _Delegate();

  @override
  bool isSupported(Locale locale) => true;

  @override
  Future<MaterialLocalizations> load(Locale locale) =>
      SynchronousFuture(const PersianMaterialLabels());

  @override
  bool shouldReload(_Delegate old) => false;
}
