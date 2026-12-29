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

  // Home.
  static const noCasesTitle = 'هنوز پرونده‌ای نیست';
  static const noCasesMessage = 'در این نسخه پرونده‌ای گذاشته نشده است.';
  static const loadFailed = 'پرونده‌ها باز نشدند.';
  static String minutes(int count) => toPersianDigits('حدود $count دقیقه');
  static const goal = 'هدف';
  static const startCase = 'شروع پرونده';
  static const continueCase = 'ادامهٔ پرونده';
  static const openCase = 'باز کردن پرونده';

  // Case screens.
  static const navMessages = 'پیام‌ها';
  static const navEvidence = 'مدارک';
  static const navNotebook = 'دفترچه';
  static const evidenceSoonTitle = 'بخش مدارک هنوز ساخته نشده';
  static const notebookSoonTitle = 'دفترچه هنوز ساخته نشده';
  static const soonMessage =
      'در نسخهٔ بعدی اضافه می‌شود. پیشرفت شما نگه داشته می‌شود.';
  static const noMessages = 'هنوز پیامی نیست';
  static const waitingForYou = 'منتظر شما';
  static const newMessages = 'پیام‌های تازه';
  static const nextMessage = 'پیام بعدی';
  static String newMessageIn(String thread) => 'پیام تازه در «$thread»';
  static String continueIn(String thread) => 'ادامه در گفت‌وگوی «$thread»';
  static const open = 'رفتن';
  static const soundUnavailable = 'صدا در دسترس نیست؛ متن آن را بخوانید.';
  static const imageUnavailable = 'تصویر هنوز آماده نیست';

  // Calls.
  static const incomingCall = 'تماس ورودی';
  static String callFrom(String name) => 'تماس ورودی از $name';
  static const answerCall = 'پاسخ دادن';
  static const endCall = 'پایان تماس';
  static const callTranscript = 'متن تماس';

  // Puzzles, until their screens exist.
  static const puzzleWaiting = 'یک معما منتظر شماست.';
  static const openPuzzle = 'دیدن معما';
  static const puzzleTitle = 'معما';
  static const puzzleNotBuiltTitle = 'این بخش هنوز ساخته نشده';
  static const puzzleNotBuiltMessage =
      'معماها در نسخهٔ بعدی اضافه می‌شوند. تا آن وقت بازی از اینجا جلوتر '
      'نمی‌رود. پیشرفت شما نگه داشته می‌شود.';

  // Session.
  static const writeFailed = 'پیشرفت تازه ذخیره نشد.';
  static const recovered =
      'آخرین ذخیره خوانده نشد. بازی از ذخیرهٔ پیش از آن ادامه پیدا می‌کند.';
  static const gotIt = 'متوجه شدم';
  static const startOverQuestion = 'از اول شروع می‌کنید؟';
  static const startOverExplain =
      'پرونده از ابتدا شروع می‌شود. فایل ذخیرهٔ قبلی پاک نمی‌شود و روی گوشی '
      'نگه داشته می‌شود.';
  static const cancel = 'انصراف';
  static const startOverFailed = 'شروع دوباره انجام نشد. دوباره تلاش کنید.';
  static const returnHome = 'بازگشت به خانه';
  static const caseEnded = 'پرونده به پایان رسید';
  static const seeEnding = 'دیدن پایان';
  static const historyUnreadableMessage =
      'تاریخچهٔ این دور دیگر خوانده نمی‌شود و نمی‌توان آن را ادامه داد. با '
      'شروع دوباره، ذخیرهٔ قبلی هم نگه داشته می‌شود.';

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
