/// Every label of the interface. None of it is story text.
library;

import 'display_text.dart';

abstract final class Strings {
  static const appTitle = 'آخرین بازدید';

  // Common.
  static const back = 'بازگشت';
  static const close = 'بستن';
  static const retry = 'تلاش دوباره';
  static const loading = 'در حال آماده‌سازی…';
  static const somethingWrong = 'مشکلی پیش آمد';

  /// Shown where a case text is not in the installed package.
  static const textUnavailable = '[متن در دسترس نیست]';

  // Chat.
  static String lastSeen(String time) =>
      'آخرین بازدید ${toPersianDigits(time)}';
  static String unread(int count) => toPersianDigits('$count پیام خوانده‌نشده');
  static const you = 'شما';
  static String typing(String name) => '$name در حال نوشتن است';
  static const playVoice = 'پخش پیام صوتی';
  static const pauseVoice = 'توقف پیام صوتی';
  static const voiceMessage = 'پیام صوتی';
  static const call = 'تماس';
  static const missedCall = 'تماس بی‌پاسخ';
  static const chooseReply = 'پاسخ خود را انتخاب کنید';

  // Evidence, notebook, puzzles.
  static const clue = 'سرنخ پیداشده';
  static const conclusion = 'برداشت شما (ثابت‌نشده)';
  static const selected = 'انتخاب‌شده';
  static const codeLabel = 'رمز';
  static const submit = 'ثبت پاسخ';
  static const wrongAnswer = 'درست نبود. دوباره تلاش کنید.';
  static const hints = 'راهنمایی';
  static String hint(int number) => toPersianDigits('راهنمایی $number');
  static String showHint(int number, int total) =>
      toPersianDigits('دیدن راهنمایی $number از $total');
  static const allHintsShown = 'همهٔ راهنمایی‌ها را دیدید';

  // Notices.
  static const historyFullTitle = 'این دور به پایان طول مجاز رسید';
  static const historyFullMessage =
      'دیگر نمی‌توان این دور را ادامه داد. تاریخچهٔ آن خواندنی می‌ماند. '
      'با شروع دوباره، ذخیرهٔ قبلی هم نگه داشته می‌شود.';
  static const keepReading = 'خواندن تاریخچه';
  static const saveUnreadableTitle = 'ذخیرهٔ بازی خوانده نشد';
  static const saveUnreadableMessage =
      'فایل ذخیره پاک یا بازنویسی نشده است. می‌توانید دوباره تلاش کنید یا '
      'از اول شروع کنید. با شروع دوباره، فایل قبلی هم نگه داشته می‌شود.';
  static const startOver = 'شروع دوباره';

  // Placeholder home, until the case list exists.
  static const noCasesTitle = 'هنوز پرونده‌ای نیست';
  static const noCasesMessage = 'پرونده‌ها در نسخهٔ بعدی اضافه می‌شوند.';

  // Technology proof (mock flavor only).
  static const developerTools = 'ابزار توسعه';
  static const gallery = 'نمونهٔ اجزا';
  static const proofTitle = 'آزمایش فنی';
  static const store = 'فروشگاه این نسخه';
  static const sdkLinked = 'کتابخانهٔ پرداخت فروشگاه متصل است';
  static const sdkNotLinked = 'بدون کتابخانهٔ پرداخت';
  static const coldStart = 'زمان راه‌اندازی سرد';
  static const unavailable = 'در دسترس نیست';
  static const notColdStart = 'این بار راه‌اندازی سرد نبود';
  static const uncertain = '(نامطمئن)';
  static const coldStartsRecorded = 'راه‌اندازی‌های ثبت‌شده';
  static const commit = 'نسخهٔ کد';
  static const benchmarkInterrupted =
      'آزمون نامعتبر شد، چون برنامه از جلوی صفحه کنار رفت. دوباره اجرا کنید.';
  static const openChat = 'باز کردن گفت‌وگو';
  static const chatTitle = 'گفت‌وگوی آزمایشی';
  static const startBenchmark = 'شروع آزمون سرعت';
  static const benchmarkRunning = 'آزمون در حال اجراست؛ صفحه را لمس نکنید';
  static const reportTitle = 'گزارش آزمون';
  static const copy = 'کپی گزارش';
  static const copied = 'گزارش کپی شد';
  static const debugWarning = 'نسخهٔ debug است: عددهای این گزارش معتبر نیستند.';
}
