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
