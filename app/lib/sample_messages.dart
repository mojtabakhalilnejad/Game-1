/// Invented, generic chat lines that stress Persian and mixed-direction text.
class SampleMessage {
  const SampleMessage({
    required this.number,
    required this.text,
    required this.time,
    required this.outgoing,
  });

  final int number;
  final String text;
  final String time;
  final bool outgoing;
}

const _templates = <String>[
  'سلام! امروز هوا خوب است.',
  'می‌خواهم فردا کمی زودتر راه بیفتم.',
  'Meeting moved to room B12.',
  'پیشنهاد من چای و کیک است؛ ژله هم گزینهٔ خوبی است.',
  'قرار ما ساعت ۱۴:۳۵ روز ۱۴۰۵/۱۰/۰۸ باشد.',
  'The bus leaves at 07:45, gate 3.',
  'نسخهٔ Android را روی گوشی Samsung امتحان کردم و Wi-Fi وصل شد.',
  'آدرس صفحه: https://example.com/fa/items?id=42&sort=new',
  'کتاب‌ها را گذاشته‌ام روی میز؛ آن‌ها را نمی‌بَری؟',
  'گل‌های باغچه بزرگ‌تر شده‌اند و گربهٔ همسایه هر روز سر می‌زند. '
      'اگر وقت داشتی بیا تا با هم عصرانه بخوریم، کمی قدم بزنیم و دربارهٔ '
      'سفر تابستان حرف بزنیم. راستی چتر آبی را هم پیدا کردم.',
  'قیمت ۲۵۰ هزار تومان بود، یعنی 250000 تومان.',
  'OK 👍',
];

/// Direction of the first strong letter, so an English message keeps its
/// punctuation at the right end. Digits and punctuation are skipped.
bool startsLeftToRight(String text) {
  final strong = RegExp(r'[A-Za-z\u0621-\u064A\u066E-\u06D3]').firstMatch(text);
  return strong != null && strong[0]!.codeUnitAt(0) < 0x0600;
}

String _two(int value) => value.toString().padLeft(2, '0');

String toPersianDigits(String text) => text.replaceAllMapped(
  RegExp('[0-9]'),
  (m) => String.fromCharCode(0x06F0 + int.parse(m[0]!)),
);

List<SampleMessage> generateMessages([int count = 500]) {
  return List.generate(count, (i) {
    final number = i + 1;
    final clock = '${_two(8 + (i ~/ 60) % 12)}:${_two(i % 60)}';
    final label = i.isEven ? toPersianDigits('$number') : '$number';
    return SampleMessage(
      number: number,
      text: '$label) ${_templates[i % _templates.length]}',
      time: i % 3 == 0 ? clock : toPersianDigits(clock),
      outgoing: i % 4 == 1 || i % 4 == 2,
    );
  });
}
