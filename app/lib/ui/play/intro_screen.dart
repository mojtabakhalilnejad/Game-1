/// How the game goes, in three short pages: before a case that has not begun,
/// and as help at any time. Nothing is stored.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../components/app_bars.dart';
import '../content_text.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'case_view.dart';

class IntroScreen extends StatefulWidget {
  const IntroScreen({super.key, required this.view, required this.start});

  final CaseView view;

  /// Leads into the case; otherwise the last button only closes.
  final bool start;

  @override
  State<IntroScreen> createState() => _IntroScreenState();
}

class _IntroScreenState extends State<IntroScreen> {
  int _page = 0;
  final _scroll = ScrollController();

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  /// Each page starts at its top. A tap or a back press counts for the page
  /// it was made on: a second one before the next frame does nothing.
  void _turn({required int from, required int to, required int count}) {
    // Back can be reported as not popped on the first page too.
    if (_page != from || to < 0 || to >= count) return;
    if (_scroll.hasClients) _scroll.jumpTo(0);
    setState(() => _page = to);
  }

  /// The last button, and skipping.
  void _leave() {
    // A second tap before the next frame must not navigate again.
    if (!isOnTop(context)) return;
    final navigator = Navigator.of(context);
    if (widget.start) {
      unawaited(navigator.pushReplacement(caseRoute(widget.view)));
    } else {
      navigator.pop();
    }
  }

  @override
  Widget build(BuildContext context) {
    final bundle = widget.view.session.bundle;
    final scoring = bundle.scenario.scoring;
    // A case without a score has nothing to say about marks.
    final pages = <(String, List<Widget>)>[
      (Strings.introFirstTitle, const [Text(Strings.introFirstText)]),
      (
        Strings.introSecondTitle,
        [
          const Text(Strings.introTone),
          const Text(Strings.introTools),
          if (scoring == null)
            const Text(Strings.introHints)
          else ...[
            Text(switch (scoring.hintCost) {
              null => Strings.introHintsFree,
              final cost => Strings.introHintsCost(cost.points, cost.max),
            }),
            const Text(Strings.introWrongAnswers),
          ],
        ],
      ),
      if (scoring != null)
        (
          Strings.reportCard,
          [
            const Text(Strings.introScoring),
            for (final section in scoring.sections)
              MergeSemantics(
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  spacing: Spacing.sm,
                  children: [
                    Expanded(
                      child: ContentText(
                        bundle.text(section.titleKey),
                        style: TextStyles.label,
                      ),
                    ),
                    Text(
                      Strings.points(
                        section.criteria.fold(0, (sum, c) => sum + c.points),
                      ),
                      style: TextStyles.label.copyWith(color: AppColors.amber),
                    ),
                  ],
                ),
              ),
          ],
        ),
    ];
    // The page drawn now, which the callbacks below belong to.
    final page = _page;
    final (title, body) = pages[page];
    final last = page == pages.length - 1;

    // Back goes one page back, then leaves.
    return PopScope(
      canPop: page == 0,
      onPopInvokedWithResult: (popped, _) {
        if (!popped) _turn(from: page, to: page - 1, count: pages.length);
      },
      child: Scaffold(
        appBar: const GameAppBar(title: Strings.help),
        body: SafeArea(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                // Seen whenever there is more to read below.
                child: Scrollbar(
                  controller: _scroll,
                  thumbVisibility: true,
                  child: SingleChildScrollView(
                    controller: _scroll,
                    padding: const EdgeInsets.all(Spacing.xl),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      spacing: Spacing.lg,
                      children: [
                        Text(
                          Strings.introPage(page + 1, pages.length),
                          style: TextStyles.small.copyWith(
                            color: AppColors.textMuted,
                          ),
                        ),
                        Semantics(
                          header: true,
                          liveRegion: true,
                          child: Text(
                            title,
                            style: TextStyles.display.copyWith(fontSize: 24),
                          ),
                        ),
                        ...body,
                      ],
                    ),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.all(Spacing.lg),
                child: Wrap(
                  alignment: WrapAlignment.spaceBetween,
                  spacing: Spacing.sm,
                  runSpacing: Spacing.sm,
                  children: [
                    FilledButton(
                      onPressed: last
                          ? _leave
                          : () => _turn(
                              from: page,
                              to: page + 1,
                              count: pages.length,
                            ),
                      child: Text(
                        !last
                            ? Strings.introNext
                            : widget.start
                            ? Strings.introStart
                            : Strings.close,
                      ),
                    ),
                    // On the last page the first button already leaves.
                    if (!last)
                      TextButton(
                        onPressed: _leave,
                        child: Text(
                          widget.start ? Strings.introSkip : Strings.close,
                        ),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
