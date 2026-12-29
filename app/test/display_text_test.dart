import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/display_text.dart';

String iso(String s) => '\u2066$s\u2069';

void main() {
  test('isolates hyphenated numbers after Persian letters', () {
    expect(
      isolateDigitRuns('تاریخ ۲ 2026-12-29'),
      'تاریخ ۲ ${iso('2026-12-29')}',
    );
    expect(
      isolateDigitRuns('روز ۱۴۰۵-۱۰-۰۸ و 0912-345-6789.'),
      'روز ${iso('۱۴۰۵-۱۰-۰۸')} و ${iso('0912-345-6789')}.',
    );
  });

  test('leaves minus signs, hyphenated words and Latin text alone', () {
    for (final text in [
      'دمای -5 درجه',
      'حاصل 5 - 3',
      'پیش-نویس و Wi-Fi',
      '2026-12-29',
      'Call 0912-345-6789 now',
      'Android 2026-12-29 آماده است',
      'نشانی https://example.com/2026-12-29',
      'اتاق B12-14',
    ]) {
      expect(isolateDigitRuns(text), text);
    }
  });

  test('never wraps twice', () {
    final once = isolateDigitRuns('تاریخ 2026-12-29');
    expect(isolateDigitRuns(once), once);
    final already = 'تاریخ \u2067روز 2026-12-29\u2069';
    expect(isolateDigitRuns(already), already);
  });
}
