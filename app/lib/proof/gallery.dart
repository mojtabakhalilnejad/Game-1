/// Every component with invented sample text, for the golden tests and the
/// mock flavor's gallery screen. Callbacks do nothing.
library;

import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../ui/components/app_bars.dart';
import '../ui/components/cards.dart';
import '../ui/components/chat_list_row.dart';
import '../ui/components/chat_parts.dart';
import '../ui/components/message_bubble.dart';
import '../ui/components/notebook.dart';
import '../ui/components/notices.dart';
import '../ui/components/puzzle.dart';
import '../ui/components/states.dart';
import '../ui/content_text.dart';
import '../ui/theme/theme.dart';

void _nothing() {}

/// A drawn PNG standing in for a photo.
final ImageProvider samplePicture = MemoryImage(
  base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAAPAAAACgCAIAAAC9uXYyAAAB+UlEQVR42u3SQQ0A'
    'IAwAsTmaE5ShBi9zgJC54MGanIJLI9eWviksENAS0BLQEtACWgJaAloCWgJaQEtA'
    'S0BLQEtAC2gJaAloCWgJaAEtAS0BLQEtAS2gJaAloCWgpcGgb51RAQ000EADDTTQ'
    'QAMNNNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMN'
    'NNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBA'
    'Aw000EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBAAw00'
    '0EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBAAw000EAD'
    'DTTQQAMNNNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBAAw000EADDTTQ'
    'QAMNNNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMN'
    'NNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBAAw000EADDTTQQAMNNNBA'
    'Aw20BLQEtICWgJaAloCWgBbQEtAS0BLQEtACWgJaAloCWgJaQEtAS0BLQEtAC2gJ'
    'aAloCWgJaAEtAS09rgEeo4gbPjcF/wAAAABJRU5ErkJggg==',
  ),
);

const _nav = [
  NavItem(icon: Icons.chat_bubble_outline, label: 'پیام‌ها', badge: 2),
  NavItem(icon: Icons.folder_outlined, label: 'مدارک'),
  NavItem(icon: Icons.menu_book_outlined, label: 'دفترچه'),
];

List<Widget> chatSamples() => [
  const SizedBox(
    height: Sizes.appBar,
    child: GameAppBar(
      title: 'نگار نمونه',
      subtitle: 'آخرین بازدید ۱۸:۲۰',
      showAvatar: true,
    ),
  ),
  const ChatListRow(
    name: 'نگار نمونه',
    preview: 'فردا ساعت ۹ می‌بینمت، کنار درِ کتابخانهٔ مرکزی',
    time: '18:20',
    lastSeen: '18:25',
    unread: 2,
    onTap: _nothing,
  ),
  const DateSeparator('شنبه 3 بهمن'),
  const SystemMessage('این گفت‌وگو تازه باز شد.'),
  const MessageBubble(
    sender: 'نگار',
    time: '18:02',
    child: ContentText('سلام! کلید انباری را روی میز گذاشتی؟'),
  ),
  const MessageBubble(
    sender: '',
    time: '18:03',
    outgoing: true,
    child: ContentText('بله، کنار گلدان است.'),
  ),
  const MessageBubble(
    sender: 'نگار',
    time: '18:04',
    child: ContentText('Meeting moved to room B12.'),
  ),
  MessageBubble(
    sender: 'نگار',
    time: '18:05',
    child: ImageContent(
      image: samplePicture,
      description: 'عکس یک دیوار خالی',
      caption: 'همین عکس را تاریخ 2026-12-29 گرفتم.',
    ),
  ),
  const MessageBubble(
    sender: 'نگار',
    time: '18:06',
    child: VoiceContent(
      duration: Duration(seconds: 9),
      progress: 0.4,
      playing: false,
      onToggle: _nothing,
    ),
  ),
  const MessageBubble(
    sender: 'نگار',
    time: '18:07',
    child: CallContent(missed: true, onOpen: _nothing),
  ),
  const MessageBubble(
    sender: '',
    time: '18:09',
    outgoing: true,
    child: CallContent(duration: Duration(seconds: 75), onOpen: _nothing),
  ),
  const TypingIndicator(name: 'نگار'),
  Padding(
    padding: const EdgeInsets.symmetric(horizontal: Spacing.md),
    child: ChoiceButtons(
      options: const [
        'آخرین بار کی آن را دیدی؟',
        'مطمئنی کسی جابه‌جایش نکرده؟',
      ],
      onChosen: (_) {},
    ),
  ),
  const SizedBox(height: Spacing.sm),
  GameBottomNav(items: _nav, selected: 0, onSelected: (_) {}),
];

List<Widget> investigationSamples(TextEditingController code) {
  const gap = SizedBox(height: Spacing.sm);
  final cards = <Widget>[
    const EvidenceCard(
      title: 'رسید نانوایی',
      detail: 'ساعت ۰۷:۱۵، دو عدد نان',
      icon: Icons.receipt_long,
      onTap: _nothing,
    ),
    gap,
    const EvidenceCard(
      title: 'Photo IMG_0412',
      detail: 'دوربین راهرو',
      icon: Icons.photo_outlined,
      onTap: _nothing,
      selected: true,
    ),
    gap,
    const DocumentCard(
      title: 'برگی از یک دفتر قدیمی',
      manuscript: 'بهار آمد و باغ پر گل شد\nچراغ خانه روشن ماند',
      body: 'گوشهٔ برگ تا خورده و جوهر در دو جا پخش شده است.',
      footer: 'شمارهٔ ۱۲',
    ),
    gap,
    const NotebookEntry.clue(
      text: 'برق محله ساعت ۲۱:۰۰ قطع شد.',
      source: 'پیامک ادارهٔ برق',
    ),
    gap,
    const NotebookEntry.conclusion(text: 'شاید کسی کلید دوم داشته است.'),
    gap,
    const TimelineItem(
      time: '21:00',
      title: 'برق رفت',
      source: 'پیامک',
      isFirst: true,
    ),
    const TimelineItem(time: '21:25', title: 'درِ انباری باز شد', isLast: true),
  ];
  return [
    Padding(
      padding: const EdgeInsets.symmetric(horizontal: Spacing.lg),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: cards,
      ),
    ),
    PuzzleFrame(
      prompt: 'رمز چهار رقمی جعبه چیست؟',
      wrong: true,
      onSubmit: _nothing,
      hints: const HintPanel(
        revealed: ['به تاریخ پشت عکس نگاه کنید.'],
        onRequest: _nothing,
      ),
      child: CodeInput(controller: code),
    ),
  ];
}

List<Widget> noticeSamples() => [
  NoticeDialog.historyFull(onKeepReading: _nothing, onStartOver: _nothing),
  NoticeDialog.saveUnreadable(onRetry: _nothing, onStartOver: _nothing),
  const LoadingState(),
  const EmptyState(
    icon: Icons.folder_open,
    title: 'هنوز مدرکی نیست',
    message: 'هر چه پیدا کنید اینجا می‌آید.',
  ),
  const ErrorState(message: 'تصویر باز نشد.', onRetry: _nothing),
];
