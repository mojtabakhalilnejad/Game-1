import 'dart:async';
import 'dart:math';

import 'package:detective_engine/detective_engine.dart';
import 'package:material_ui/material_ui.dart';

import '../components/app_bars.dart';
import '../components/chat_parts.dart';
import '../components/notices.dart';
import '../session/game_session.dart';
import '../session/projection.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'case_view.dart';
import 'chat_items.dart';
import 'session_notices.dart';
import 'waiting_cards.dart';
import 'watches_case.dart';

/// How long the next message "is being typed": short, longer for a longer
/// text, never long.
Duration typingDelay(int length) =>
    Duration(milliseconds: min(300 + 15 * length, 1600));

/// With more lines than this at opening, the list is anchored at its end, so
/// that a long history is not laid out to get there.
const _anchorAtEnd = 30;

Route<void> chatRoute(CaseView view, String threadId) =>
    MaterialPageRoute<void>(
      builder: (_) => ChatScreen(view: view, threadId: threadId),
    );

void openThread(BuildContext context, CaseView view, String threadId) {
  if (!isOnTop(context)) return;
  unawaited(Navigator.of(context).push(chatRoute(view, threadId)));
}

/// The end of a lazy list is an estimate until it is built, so a jump to it can
/// land past the real end. This takes the position back while the list is being
/// laid out: nothing past the end is drawn, and nothing springs back. A spring
/// would also look like a list in motion, which the chat leaves alone.
class _NeverPastEnd extends ScrollPhysics {
  const _NeverPastEnd({super.parent});

  @override
  _NeverPastEnd applyTo(ScrollPhysics? ancestor) =>
      _NeverPastEnd(parent: buildParent(ancestor));

  @override
  double adjustPositionForNewDimensions({
    required ScrollMetrics oldPosition,
    required ScrollMetrics newPosition,
    required bool isScrolling,
    required double velocity,
  }) => newPosition.pixels > newPosition.maxScrollExtent
      ? newPosition.maxScrollExtent
      : super.adjustPositionForNewDimensions(
          oldPosition: oldPosition,
          newPosition: newPosition,
          isScrolling: isScrolling,
          velocity: velocity,
        );
}

class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key, required this.view, required this.threadId});

  final CaseView view;
  final String threadId;

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> with WatchesCase {
  final _scroll = ScrollController();

  /// The centre of the list. A new key makes a new list: [_showNewest].
  var _newLines = GlobalKey();

  /// Lines above the centre.
  late int _split;

  /// Built once per line, so a new message does not rebuild the others.
  final Map<int, Widget> _built = {};

  /// Lines that were there at opening. They are never announced.
  late final int _initial;

  /// What the list shows.
  late List<ChatItem> _lines;

  Timer? _timer;

  /// The step the timer moves on from.
  int _timerStep = -1;

  bool _atEnd = true;
  bool _unseenBelow = false;

  /// Fingers on the list.
  int _fingers = 0;

  /// The height of the list and how far it goes, as last laid out.
  (double, double)? _room;

  @override
  CaseView get view => widget.view;

  List<ChatItem> get _items =>
      view.session.threads
          .where((t) => t.id == widget.threadId)
          .firstOrNull
          ?.items ??
      const [];

  @override
  void initState() {
    super.initState();
    _lines = _items;
    _initial = _lines.length;
    _split = _initial > _anchorAtEnd ? _initial : 0;
    _jumpToEnd();
  }

  @override
  void dispose() {
    _timer?.cancel();
    _scroll.dispose();
    super.dispose();
  }

  bool get _screenReader => MediaQuery.accessibleNavigationOf(context);

  /// The newest message of the story is here, waiting to be read.
  bool get _readingOn => switch (view.interaction) {
    AwaitContinue(:final threadId) => threadId == widget.threadId,
    _ => false,
  };

  @override
  void check() {
    if (!onScreen) {
      _stopTimer();
      return;
    }
    if (_atEnd) view.session.markRead(widget.threadId);
    ringIfDue(context, view);

    final state = view.session.state;
    // A screen reader user moves on with a button, at their own pace.
    if (state is! SessionPlaying || !_readingOn || _screenReader) {
      _stopTimer();
      return;
    }
    if (_timer != null && _timerStep == state.step) return;
    _stopTimer();
    // Scrolled up, the player is not waiting for more.
    if (!_atEnd) return;
    _timerStep = state.step;
    final delay = MediaQuery.disableAnimationsOf(context)
        ? Duration.zero
        : typingDelay(_nextLength(state.game));
    setState(() {
      final step = state.step;
      _timer = Timer(delay, () => _moveOn(step));
    });
  }

  void _stopTimer() {
    if (_timer == null) return;
    setState(() {
      _timer?.cancel();
      _timer = null;
    });
  }

  /// Also the tap that skips the wait. [step] is the one the timer or the
  /// tapped widget was made for: once the story is past it, this does nothing.
  void _moveOn(int step) {
    if (!mounted) return;
    final state = view.session.state;
    if (state is! SessionPlaying || state.step != step) return;
    _timer?.cancel();
    _timer = null;
    if (!onScreen || !_readingOn) return;
    view.session.apply(const Continue(), step: step);
  }

  /// What `Continue` would show first. Changes nothing.
  GameEvent? _nextShown(Playthrough game) => game.engine
      .reduce(game.state, const Continue())
      .events
      .where((e) => e is MessageShown || e is CallReceived)
      .firstOrNull;

  int _nextLength(Playthrough game) => switch (_nextShown(game)) {
    MessageShown(:final textKey) => view.session.bundle.text(textKey).length,
    _ => 0,
  };

  /// Who is typing here, or null.
  String? get _typist {
    final state = view.session.state;
    if (_timer == null || state is! SessionPlaying) return null;
    final next = _nextShown(state.game);
    if (next is! MessageShown || next.threadId != widget.threadId) return null;
    final character = view.session.bundle.scenario.characters[next.from];
    return character == null || character.isPlayer
        ? null
        : view.session.bundle.characterName(next.from);
  }

  // ------------------------------------------------------------------ scroll

  /// A finger is on the list, or it is still moving. Then it is the player's.
  bool get _inHand =>
      _fingers > 0 ||
      (_scroll.hasClients && _scroll.position.isScrollingNotifier.value);

  /// [asked] for by the player: then a finger resting on the list is no reason
  /// to stay.
  void _jumpToEnd({bool asked = false, int tries = 5}) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_atEnd || !_scroll.hasClients) return;
      if (!asked && _inHand) return;
      final position = _scroll.position;
      if ((position.maxScrollExtent - position.pixels).abs() < 0.5) return;
      _scroll.jumpTo(position.maxScrollExtent);
      // The end of a lazy list is an estimate until it is built.
      if (tries > 1) _jumpToEnd(asked: asked, tries: tries - 1);
    });
    // Or the jump would wait for some later frame, after the player moved.
    WidgetsBinding.instance.ensureVisualUpdate();
  }

  bool _onScroll(ScrollNotification notification) {
    if (notification.depth != 0 || notification is! ScrollUpdateNotification) {
      return false;
    }
    // Our own jumps have no drag and must not count as leaving the end.
    // With a message waiting below, only the end itself shows it: all but the
    // margin under the last line. The typing row that made way for the message
    // can leave less than a touch target of it hidden.
    final near = _unseenBelow ? Spacing.xs : Sizes.touch;
    _setAtEnd(notification.metrics.extentAfter < near);
    return false;
  }

  void _setAtEnd(bool atEnd) {
    if (atEnd == _atEnd) return;
    _atEnd = atEnd;
    if (atEnd) {
      setState(() => _unseenBelow = false);
      scheduleCheck();
    }
  }

  /// Replies, the keyboard or larger text changed the room: stay at the end.
  bool _onMetrics(ScrollMetricsNotification notification) {
    final metrics = notification.metrics;
    final room = (metrics.viewportDimension, metrics.maxScrollExtent);
    // Also sent when only the position changed, which is not a reason to move.
    if (notification.depth != 0 || room == _room) return false;
    _room = room;
    // Nothing is below, so nothing is unseen.
    if (metrics.extentAfter < 0.5) _setAtEnd(true);
    if (_atEnd) _jumpToEnd();
    return false;
  }

  void _showNewest() {
    // Asked for: this ends a fling. Also before a new list replaces this one,
    // or a reply arriving now would find the old one still in motion.
    if (_scroll.hasClients) _scroll.jumpTo(_scroll.offset);
    // A jump lays out every line on the way. From more than three screens up,
    // a new list is built instead, anchored at the newest line.
    final far =
        _scroll.hasClients &&
        _scroll.position.extentAfter > 3 * _scroll.position.viewportDimension;
    setState(() {
      _atEnd = true;
      _unseenBelow = false;
      if (far) {
        _newLines = GlobalKey();
        _split = _lines.length;
        _room = null;
      }
    });
    _jumpToEnd(asked: true);
    scheduleCheck();
  }

  // ------------------------------------------------------------------- build

  Widget _line(List<ChatItem> items, int index) {
    final line = _built[index] ??= ChatItemView(
      bundle: view.session.bundle,
      item: items[index],
      onOpenCall: _openCall,
    );
    final item = items[index];
    final live =
        index == items.length - 1 &&
        index >= _initial &&
        (item is CallItem || (item is MessageItem && !item.outgoing));
    // One node per line: sender, text. A new one is announced once.
    return MergeSemantics(
      key: ValueKey(index),
      child: Semantics(liveRegion: live, child: line),
    );
  }

  void _openCall(CallItem call) {
    final game = view.session.state.game;
    if (view.interaction is AwaitCall &&
        call.step == (game?.history.length ?? 0) - 1) {
      openPendingCall(context, view);
    } else {
      openTranscript(context, view, call);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bundle = view.session.bundle;
    // History only grows. It shrinks when the case starts over, and then
    // this screen is on its way out and keeps what it showed.
    final latest = _items;
    if (latest.length > _lines.length) {
      // The list does not move in the player's hand: the message waits below.
      if (_inHand) _atEnd = false;
      if (_atEnd) {
        _jumpToEnd();
      } else {
        _unseenBelow = true;
      }
    }
    if (latest.length >= _lines.length) _lines = latest;
    final items = _lines;
    final split = _split;
    final thread = bundle.scenario.threads[widget.threadId];
    final role = thread?.characters.length == 1
        ? bundle.scenario.characters[thread!.characters.single]?.roleKey
        : null;
    final typist = _typist;
    // For the taps on what is drawn now.
    final step = view.session.state.game?.state.actionCount ?? -1;

    return Scaffold(
      appBar: GameAppBar(
        title: bundle.threadTitle(widget.threadId),
        subtitle: role == null ? null : bundle.text(role),
        showAvatar: true,
      ),
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, constraints) => Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SessionNotices(view: view),
              Expanded(
                child: Stack(
                  children: [
                    Positioned.fill(child: _list(items, split, step)),
                    if (_unseenBelow)
                      Positioned(
                        bottom: Spacing.sm,
                        left: 0,
                        right: 0,
                        child: Center(
                          child: FilledButton.icon(
                            onPressed: _showNewest,
                            icon: const Icon(Icons.arrow_downward),
                            label: const Text(Strings.newMessages),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
              if (typist != null)
                InkWell(
                  onTap: () => _moveOn(step),
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(minHeight: Sizes.touch),
                    child: TypingIndicator(name: typist),
                  ),
                ),
              // Replies and cards never take more than half of the screen.
              ConstrainedBox(
                constraints: BoxConstraints(
                  maxHeight: constraints.maxHeight / 2,
                ),
                child: SingleChildScrollView(child: _bottom()),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _list(List<ChatItem> items, int split, int step) {
    return NotificationListener<ScrollMetricsNotification>(
      onNotification: _onMetrics,
      child: NotificationListener<ScrollNotification>(
        onNotification: _onScroll,
        child: Listener(
          onPointerDown: (_) => _fingers++,
          onPointerUp: (_) => _fingers--,
          onPointerCancel: (_) => _fingers--,
          child: GestureDetector(
            behavior: HitTestBehavior.translucent,
            excludeFromSemantics: true,
            onTap: () {
              if (_timer != null) _moveOn(step);
            },
            child: KeyedSubtree(
              key: ObjectKey(_newLines),
              child: CustomScrollView(
                key: const Key('chat-lines'),
                controller: _scroll,
                physics: const _NeverPastEnd(),
                center: _newLines,
                anchor: split == 0 ? 0 : 1,
                slivers: [
                  // Grows upwards from the centre.
                  SliverList.builder(
                    itemCount: split,
                    itemBuilder: (_, i) => _line(items, split - 1 - i),
                  ),
                  SliverList.builder(
                    key: _newLines,
                    itemCount: items.length - split,
                    itemBuilder: (_, i) => _line(items, split + i),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _bottom() {
    final state = view.session.state;
    final bundle = view.session.bundle;
    if (state is SessionEnded) {
      return InlineNotice(
        icon: Icons.flag_outlined,
        title: Strings.caseEnded,
        message: bundle.text(bundle.scenario.endings[state.endingId]?.titleKey),
        actions: [
          NoticeAction(
            Strings.seeEnding,
            () => backToCase(context),
            primary: true,
          ),
        ],
      );
    }
    final interaction = view.interaction;
    final target = switch (interaction) {
      AwaitContinue(:final threadId) => threadId,
      AwaitChoice(:final threadId) => threadId,
      _ => null,
    };
    if (target != null && target != widget.threadId) {
      return _elsewhere(target);
    }
    if (state is SessionPlaying && interaction is AwaitChoice) {
      // Taken now: a second tap still carries the old step and does nothing.
      final step = state.step;
      return Padding(
        padding: const EdgeInsets.all(Spacing.sm),
        child: ChoiceButtons(
          options: [
            for (final option in interaction.options)
              bundle.text(option.textKey),
          ],
          onChosen: (i) {
            // Answering is reading the end of the chat.
            _showNewest();
            view.session.apply(
              ChooseOption(interaction.options[i].id),
              step: step,
            );
          },
        ),
      );
    }
    if (state is SessionPlaying &&
        interaction is AwaitContinue &&
        _screenReader) {
      final step = state.step;
      return Padding(
        padding: const EdgeInsets.all(Spacing.sm),
        child: OutlinedButton(
          onPressed: () => view.session.apply(const Continue(), step: step),
          child: const Text(Strings.nextMessage),
        ),
      );
    }
    return WaitingCard(view: view);
  }

  /// The story goes on in another chat.
  Widget _elsewhere(String threadId) {
    final name = view.session.bundle.threadTitle(threadId);
    final unread = view.session.threads.any(
      (t) => t.id == threadId && t.unread > 0,
    );
    return Semantics(
      liveRegion: true,
      child: InlineNotice(
        icon: unread ? Icons.mark_chat_unread_outlined : Icons.forum_outlined,
        message: unread ? Strings.newMessageIn(name) : Strings.continueIn(name),
        actions: [
          NoticeAction(Strings.open, () {
            if (!isOnTop(context)) return;
            unawaited(
              Navigator.of(context).pushReplacement(chatRoute(view, threadId)),
            );
          }, primary: true),
        ],
      ),
    );
  }
}
