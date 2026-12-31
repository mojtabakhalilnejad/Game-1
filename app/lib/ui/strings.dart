/// Every label of the interface. None of it is story text.
library;

import 'package:detective_engine/detective_engine.dart' show NotCounted;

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
  static String callWith(String name) => 'تماس از $name';
  static const missedCall = 'تماس بی‌پاسخ';
  static const chooseReply = 'پاسخ خود را انتخاب کنید';

  // Evidence, notebook, puzzles.
  static const clue = 'سرنخ پیداشده';
  static const conclusion = 'برداشت شما (ثابت‌نشده)';
  static const selected = 'انتخاب‌شده';

  // Evidence.
  static const newEvidence = 'تازه';
  static const noEvidenceTitle = 'هنوز مدرکی نیست';
  static const noEvidenceMessage = 'هر چه پیدا کنید اینجا می‌آید.';
  static const kindPhoto = 'عکس';
  static const kindMessage = 'پیام';
  static const kindLog = 'گزارش ثبت‌شده';
  static const kindRecording = 'صدای ضبط‌شده';
  static const kindDocument = 'سند';
  static const kindObject = 'شیء';
  static const enlarge = 'بزرگ‌نمایی تصویر';
  static const zoomIn = 'بزرگ‌تر';
  static const zoomOut = 'کوچک‌تر';

  // Notebook.
  static const tabFindings = 'یافته‌ها';
  static const tabTimeline = 'خط زمانی';
  static const tabPeople = 'آدم‌ها';
  static const currentGoal = 'هدف فعلی';
  static const cluesHeading = 'سرنخ‌ها';
  static const conclusionsHeading = 'برداشت‌های شما';
  static const noCluesMessage = 'هنوز سرنخی پیدا نکرده‌اید.';
  static const noConclusions = 'هنوز برداشتی ثبت نکرده‌اید.';
  static const noTimelineTitle = 'خط زمانی هنوز خالی است';
  static const noTimelineMessage = 'آنچه روشن شود اینجا به ترتیب می‌آید.';
  static const noPeopleTitle = 'هنوز با کسی آشنا نشده‌اید';
  static const noPeopleMessage = 'هر کس با شما حرف بزند اینجا می‌آید.';
  static String doesNotFit(String evidence, String statement) =>
      'مدرک «$evidence» با این حرف جور در نمی‌آید: $statement';

  // Puzzle screens.
  static const seeEvidence = 'دیدن مدارک';
  static const codeTooLong = 'پاسخ از ۲۵۶ نویسه بلندتر است. کوتاه‌ترش کنید.';
  static const orderHelp =
      'برای جابه‌جا کردن، دکمه‌های بالا و پایین را بزنید یا دسته را بکشید.';
  static const dragHandle = 'کشیدن';
  static const moveUp = 'بالا بردن';
  static const moveDown = 'پایین بردن';
  static const moveToStart = 'بردن به اول';
  static const moveToEnd = 'بردن به آخر';
  static String moveItemUp(String item) => 'بالا بردن «$item»';
  static String moveItemDown(String item) => 'پایین بردن «$item»';
  static String movedTo(String item, int place) =>
      toPersianDigits('«$item» به جایگاه $place رفت.');
  static const noChoices = 'مدرکی برای انتخاب ندارید.';
  static const accusationQuestion = 'گزارش نهایی را ثبت می‌کنید؟';
  static const accusationFinal = 'بعد از ثبت، نمی‌توان آن را تغییر داد.';
  static const fileReport = 'ثبت نهایی';
  static const reviewReport = 'بازبینی';
  static const solved = 'پاسخ درست بود';
  static const reportFiled = 'گزارش ثبت شد';
  static const backToChat = 'بازگشت به گفت‌وگو';
  static const actionRefused = 'این کار انجام نشد. دوباره تلاش کنید.';
  static String hintCount(int shown, int total) =>
      toPersianDigits('راهنمایی‌های دیده‌شده: $shown از $total');
  static const lastHintQuestion = 'آخرین راهنمایی را می‌خواهید؟';
  static const lastHintExplain = 'این راهنمایی تقریباً پاسخ را می‌گوید.';
  static const showLastHint = 'نشان بده';
  static const codeLabel = 'رمز';
  static const submit = 'ثبت پاسخ';
  static const wrongAnswer = 'درست نبود. دوباره تلاش کنید.';
  static const hints = 'راهنمایی';
  static String hint(int number) => toPersianDigits('راهنمایی $number');
  static String showHint(int number, int total) =>
      toPersianDigits('دیدن راهنمایی $number از $total');
  static const allHintsShown = 'همهٔ راهنمایی‌ها را دیدید';
  static String nextHintCosts(int points) =>
      toPersianDigits('راهنمایی بعدی $points نمره کم می‌کند.');

  /// At the cap and after the report alike, so it gives no reason.
  static const nextHintFree = 'راهنمایی بعدی از نمره کم نمی‌کند.';
  static const rereadFree = 'دوباره خواندن راهنمایی‌ها از نمره کم نمی‌کند.';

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

  // A locked case (ADR 0004).
  static const caseLocked = 'قفل';
  static const unlockWithAd = 'باز کردن با دیدن یک تبلیغ';
  static const unlockExplain =
      'با یک بار دیدن کامل تبلیغ، این پرونده برای همیشه روی این گوشی باز می‌شود.';
  static const adShowing = 'در حال نمایش تبلیغ…';
  static const caseUnlocked = 'پرونده باز شد.';
  static const adDismissed = 'تبلیغ تا آخر دیده نشد؛ پرونده هنوز قفل است.';
  static const adDeclined = 'رضایت داده نشد؛ پرونده همچنان قفل است';
  static const adUnavailable =
      'الان تبلیغی در دسترس نیست. اینترنت را بررسی کنید و دوباره تلاش کنید.';
  static const adFailed =
      'تبلیغ نمایش داده نشد؛ پرونده هنوز قفل است. دوباره تلاش کنید.';
  static const adRestart =
      'پرونده باز نشد. برای تلاش دوباره، بازی را کامل ببندید و دوباره باز کنید.';
  static const unlockNotStored =
      'پرونده باز است، ولی این باز شدن ذخیره نشد؛ شاید بعد از بستن برنامه دوباره تبلیغ بخواهد.';
  static const accessBadRules =
      'اطلاعات قفل پرونده‌ها در این نسخه خراب است. برنامه را به‌روز کنید.';
  static const accessNewer =
      'فهرست پرونده‌های بازشده را نسخهٔ تازه‌تری از برنامه نوشته است. برنامه را به‌روز کنید. چیزی پاک نشده است.';
  static const accessUnreadable =
      'فهرست پرونده‌های بازشده خوانده نشد. چیزی پاک نشده است.';

  // Before a real ad: what the advertising company gets, then the wait.
  static const adConsentTitle = 'پیش از نمایش تبلیغ';
  static const adConsentIntro =
      'برای نمایش تبلیغ، شرکت تبلیغاتی Adivery به اینترنت وصل می‌شود و '
      'اطلاعاتی از این گوشی دریافت می‌کند، از جمله:';
  static const adConsentApps = 'فهرست برنامه‌های نصب‌شده';
  static const adConsentModel = 'مدل گوشی و نسخهٔ اندروید';
  static const adConsentScreen = 'مشخصات صفحه‌نمایش';
  static const adConsentOperator = 'اپراتور شبکه';
  static const adConsentStore = 'فروشگاهی که برنامه از آن نصب شده است';
  static const adConsentGame = 'نسخهٔ بازی و زمان نصب آن';
  static const adConsentNetwork = 'موقعیت تقریبی از روی نشانی اینترنتی (IP)';
  static const adConsentEvents = 'رویدادهای تبلیغ و گزارش خطاهای بخش تبلیغ';
  static const adConsentNotSent =
      'خود بازی چیزی دربارهٔ نام یا پیشرفت شما نمی‌فرستد.';
  static const adConsentOffline =
      'پس از باز شدن قفل، پرونده بدون اینترنت اجرا می‌شود.';
  static const adPrivacyLabel = 'سیاست حریم خصوصی Adivery:';
  static const adPrivacyUrl = 'https://docs.adivery.ir/privacy-policy';
  static const adConsentStays =
      'پس از موافقت، بخش تبلیغ تا بستن برنامه فعال می‌ماند و تبلیغ بعدی را خودش '
      'دریافت می‌کند، حتی اگر بعد در همین اجرا رد کنید.';
  static const adConsentAccept = 'موافقم و تبلیغ را نشان بده';
  static const adConsentDecline = 'فعلاً نه';
  static const adFetching = 'در حال دریافت تبلیغ…';

  /// The test flavor's button.
  static const adTest = 'آزمایش تبلیغ';

  // The mock build's stand-in for an ad.
  static const standInAd = 'تبلیغ آزمایشی';
  static const standInAdExplain =
      'این تبلیغ واقعی نیست و فقط در نسخهٔ آزمایشی دیده می‌شود.';
  static const standInAdFinish = 'تا آخر دیدم';
  static const standInAdClose = 'بستن تبلیغ';

  // Case screens.
  static const navMessages = 'پیام‌ها';
  static const navEvidence = 'مدارک';
  static const navNotebook = 'دفترچه';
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

  // Puzzles.
  static const puzzleWaiting = 'یک معما منتظر شماست.';
  static const openPuzzle = 'دیدن معما';
  static const puzzleTitle = 'معما';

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

  // Report card.
  static const reportCard = 'کارنامهٔ کارآگاه';
  static const reportPreparing = 'کارنامه آماده می‌شود…';
  static const reportOldVersion =
      'این دور در نسخهٔ قبلی بازی شروع شده بود، پس کارنامه ندارد. اگر دوباره شروع کنید، در پایان نمره می‌گیرید.';
  static const reportFailed = 'کارنامهٔ این دور ساخته نشد.';
  static String outOf(int points, int max) =>
      toPersianDigits('$points از $max');
  static const criterionMet = 'انجام شد';
  static const criterionMissed = 'انجام نشد';
  static const reviewCase = 'بازبینی پرونده';
  static String hintsTaken(int count) =>
      toPersianDigits('راهنمایی‌های گرفته‌شده: $count');
  static String hintDeduction(int points) =>
      points == 0 ? 'چیزی کم نشد' : toPersianDigits('$points نمره کم شد');
  static String recordedHintDeduction(int points) =>
      toPersianDigits('کسر برای راهنمایی: $points نمره');

  // Personal record.
  static const profileTitle = 'کارنامهٔ شخصی';
  static const onThisPhone =
      'همهٔ این‌ها فقط روی همین گوشی می‌ماند و جایی فرستاده نمی‌شود.';
  static const nickname = 'لقب (دلخواه)';
  static const nicknameHint = 'بهتر است نام واقعی‌تان نباشد.';
  static const saveNickname = 'ذخیرهٔ لقب';
  static const nicknameSaved = 'لقب ذخیره شد.';
  static const nicknameRemoved = 'لقب برداشته شد.';
  static const nicknameInvalid =
      'این لقب پذیرفته نشد. کوتاه‌ترش کنید یا نویسه‌های غیرعادی را بردارید.';
  static const nicknameFailed = 'لقب ذخیره نشد. دوباره تلاش کنید.';
  static String characterCount(int count, int max) =>
      toPersianDigits('$count از $max نویسه');
  static const noResultsTitle = 'هنوز نتیجه‌ای ثبت نشده';
  static const noResultsMessage =
      'وقتی پرونده‌ای را به پایان برسانید، نتیجه‌اش اینجا می‌آید.';
  static const bestHeading = 'بهترین نمره';
  static const noBest = 'هنوز نمره‌ای ندارید که در کارنامه حساب شود.';
  static String totalOfBests(int total) =>
      toPersianDigits('جمع بهترین نمره‌ها: $total');
  static String averageOfBests(double average) =>
      'میانگین بهترین نمره‌ها: '
      '${toPersianDigits(average.toStringAsFixed(1)).replaceAll('.', '٫')}';
  static String averageLater(int cases) =>
      toPersianDigits('میانگین پس از $cases پرونده نشان داده می‌شود.');
  static const historyHeading = 'دورهای پیشین';
  static String ending(String title) => 'پایان: $title';
  static String finishedOn(String day) => 'تاریخ: $day میلادی';
  static const unknownDay = 'تاریخ نامعلوم';
  static String caseVersion(String version) =>
      'نسخهٔ پرونده: \u2066${toPersianDigits(version)}\u2069';
  static String score(int total, int max) => 'نمره: ${outOf(total, max)}';
  static const olderRubric =
      'این نمره با معیار قدیمی‌تر پرونده داده شده و با نمره‌های تازه سنجیده نمی‌شود.';
  static String doesNotCount(NotCounted reason) =>
      'این دور در کارنامهٔ شخصی شما حساب نمی‌شود: ${switch (reason) {
        NotCounted.noRunId => 'پیش از آمدن کارنامهٔ شخصی شروع شده بود.',
        NotCounted.profileDeleted => 'پیش از پاک شدن کارنامه شروع شده بود.',
        NotCounted.versionsChanged => 'بخشی از آن با نسخهٔ دیگری از بازی انجام شده است.',
        NotCounted.noRubric => 'این پرونده نمره ندارد.',
        NotCounted.journalDoesNotReplay => 'تاریخچهٔ آن با نتیجه‌اش جور درنمی‌آید.',
      }}';
  static const standingNewBest = 'بهترین نمرهٔ تازهٔ شما در این پرونده است.';
  static const standingEqual =
      'برابر با بهترین نمرهٔ شماست؛ رکورد همان دور قبلی می‌ماند.';
  static String standingBelow(int best, int max) =>
      'پایین‌تر از بهترین نمرهٔ شماست (${outOf(best, max)}).';
  static const standingNotWritten =
      'این نتیجه در کارنامهٔ شخصی ذخیره نشد. پیش از شروع دوباره، برنامه را ببندید و باز کنید.';
  static const standingUnavailable = 'کارنامهٔ شخصی اکنون خوانده نمی‌شود.';
  static const resultsLost =
      'نتیجه‌های پیشین از دست رفته‌اند. فایل خراب پاک نشده است.';
  static const profileLost =
      'فایل کارنامه خوانده نشد. اگر لقبی داشتید، دوباره بنویسید. فایل خراب پاک نشده است.';
  static const profileUnreadable =
      'فایل کارنامه اکنون خوانده نمی‌شود. چیزی پاک یا بازنویسی نشده است.';
  static const profileNewer =
      'فایل کارنامه را نسخهٔ تازه‌تری از برنامه نوشته است. برنامه را به‌روز کنید. چیزی پاک نشده است.';
  static const deleteProfile = 'پاک کردن کارنامه';
  static const deleteQuestion = 'کارنامه پاک شود؟';
  static const deleteExplain =
      'لقب و همهٔ نتیجه‌ها از این گوشی پاک می‌شود. بازی‌های ذخیره‌شده می‌مانند، ولی دورهایی که تا حالا شروع کرده‌اید دیگر در کارنامه حساب نمی‌شوند. این کار برگشت‌پذیر نیست.';
  static const delete = 'پاک شود';
  static const deleted = 'کارنامه پاک شد.';
  static const deleteFailed = 'پاک کردن انجام نشد. دوباره تلاش کنید.';

  // Introduction and help.
  static const help = 'راهنمای بازی';
  static const introFirstTitle = 'شما کارآگاه این پرونده‌اید';
  static const introFirstText =
      'با آدم‌ها حرف بزنید، مدرک جمع کنید و معماها را حل کنید. در پایان، گزارش نهایی را خودتان می‌نویسید.';
  static const introSecondTitle = 'تحقیق به شیوهٔ شما';
  static const introTone =
      'خودتان انتخاب می‌کنید چه بگویید و چه بپرسید؛ هر انتخاب پیامدی دارد.';
  static const introTools = 'مدرک‌ها و دفترچه همیشه در دسترس‌اند.';
  static const introHints = 'اگر گیر کردید، راهنمایی بگیرید.';
  static const introHintsFree =
      'اگر گیر کردید، راهنمایی بگیرید؛ از نمره کم نمی‌کند.';
  static String introHintsCost(int points, int max) => toPersianDigits(
    'اگر گیر کردید، راهنمایی بگیرید؛ هر راهنمایی تازه $points نمره کم می‌کند، '
    'در مجموع حداکثر $max نمره.',
  );
  static const introWrongAnswers =
      'در هر معما، اولین جواب اشتباه هزینه‌ای ندارد؛ اشتباه‌های بعدی کمی از نمره کم می‌کنند.';
  static const introScoring = 'در پایان از ۱۰۰ نمره می‌گیرید:';
  static String points(int count) => toPersianDigits('$count نمره');
  static String introPage(int page, int count) =>
      toPersianDigits('صفحهٔ $page از $count');
  static const introNext = 'بعدی';
  static const introStart = 'شروع تحقیق';
  static const introSkip = 'رد کردن';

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
