/// What differs between the five puzzle types: how an answer is put together.
/// Nothing here looks at a solution, except to pick the keyboard of a code.
library;

import 'package:detective_engine/detective_engine.dart';
import 'package:material_ui/material_ui.dart';

import '../components/cards.dart';
import '../components/puzzle.dart';
import '../content_text.dart';
import '../display_text.dart';
import '../session/case_bundle.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'evidence.dart';

/// The numeric keyboard only where every accepted answer is digits and any
/// kind of digit counts. Where the digit script matters, a number pad might
/// not have the one that is needed.
bool wantsNumberPad(CodePuzzle puzzle) =>
    puzzle.normalizeDigits &&
    puzzle.solutions.every(
      (s) => RegExp(r'^[0-9]+$').hasMatch(normalizeCode(s, digits: true)),
    );

/// The action that submits [draft], or null while it is incomplete.
GameAction? puzzleAnswer(Puzzle puzzle, Object? draft, Playthrough game) =>
    switch (puzzle) {
      CodePuzzle() =>
        draft is String &&
                draft.isNotEmpty &&
                draft.runes.length <= maxCodeAnswerLength
            ? SubmitCode(draft)
            : null,
      OrderPuzzle() => SubmitOrder(orderOf(puzzle, draft)),
      ContradictionPuzzle() =>
        draft is String &&
                game.engine.availableEvidence(game.state).contains(draft)
            ? SubmitEvidence(draft)
            : null,
      ImageComparePuzzle() => draft is String ? SubmitRegion(draft) : null,
      AccusationPuzzle() =>
        draft is Map<String, String> && draft.length == puzzle.fields.length
            ? SubmitAccusation(Map.unmodifiable(draft))
            : null,
    };

/// The player's order; to begin with the authored order of the items, never
/// that of the solution.
List<String> orderOf(OrderPuzzle puzzle, Object? draft) =>
    draft is List<String> ? draft : [for (final item in puzzle.items) item.id];

/// What was said, and by whom.
class StatementCard extends StatelessWidget {
  const StatementCard({super.key, required this.bundle, required this.puzzle});

  final CaseBundle bundle;
  final ContradictionPuzzle puzzle;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: Container(
      padding: const EdgeInsets.all(Spacing.lg),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(Radii.lg),
        border: Border.all(color: AppColors.outline),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: Spacing.sm,
        children: [
          ContentText(
            bundle.characterName(puzzle.character),
            style: TextStyles.caption.copyWith(color: AppColors.turquoise),
          ),
          ContentText(
            bundle.text(puzzle.statementKey),
            style: TextStyles.title,
          ),
        ],
      ),
    ),
  );
}

class PuzzleBody extends StatelessWidget {
  const PuzzleBody({
    super.key,
    required this.bundle,
    required this.game,
    required this.puzzle,
    required this.draft,
    required this.onDraft,
    required this.code,
    required this.onSubmitCode,
  });

  final CaseBundle bundle;
  final Playthrough game;
  final Puzzle puzzle;
  final Object? draft;
  final ValueChanged<Object> onDraft;

  /// The field of a code puzzle.
  final TextEditingController? code;
  final VoidCallback onSubmitCode;

  @override
  Widget build(BuildContext context) => switch (puzzle) {
    final CodePuzzle p => CodeInput(
      controller: code!,
      numeric: wantsNumberPad(p),
      persianDigits: p.normalizeDigits,
      errorText: code!.text.runes.length > maxCodeAnswerLength
          ? Strings.codeTooLong
          : null,
      onSubmitted: (_) => onSubmitCode(),
    ),
    final OrderPuzzle p => OrderList(
      items: {for (final item in p.items) item.id: bundle.text(item.labelKey)},
      order: orderOf(p, draft),
      onChanged: onDraft,
    ),
    ContradictionPuzzle() => _evidenceChoices(),
    final ImageComparePuzzle p => _compare(p),
    final AccusationPuzzle p => _accusation(p),
  };

  Widget _evidenceChoices() {
    final ids = game.engine.availableEvidence(game.state);
    if (ids.isEmpty) return const Text(Strings.noChoices);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: Spacing.sm,
      children: [
        for (final id in ids)
          EvidenceCard(
            title: bundle.text(bundle.scenario.evidence[id]?.titleKey),
            detail: bundle.text(bundle.scenario.evidence[id]?.bodyKey),
            detailLines: 2,
            icon: evidenceIcon(bundle.scenario.evidence[id]?.kind),
            selected: draft == id,
            onTap: () => onDraft(id),
          ),
      ],
    );
  }

  Widget _compare(ImageComparePuzzle p) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: Spacing.sm,
      children: [
        for (final id in p.evidence.where(game.state.evidence.contains)) ...[
          Semantics(
            header: true,
            child: ContentText(
              bundle.text(bundle.scenario.evidence[id]?.titleKey),
              style: TextStyles.title,
            ),
          ),
          EvidenceContent(bundle: bundle, id: id),
          const SizedBox(height: Spacing.sm),
        ],
        for (final region in p.regions)
          ChoiceTile(
            label: bundle.text(region.labelKey),
            selected: draft == region.id,
            onTap: () => onDraft(region.id),
          ),
      ],
    );
  }

  Widget _accusation(AccusationPuzzle p) {
    final answers = draft is Map<String, String>
        ? draft! as Map<String, String>
        : const <String, String>{};
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final field in p.fields) ...[
          Padding(
            padding: const EdgeInsets.symmetric(vertical: Spacing.sm),
            child: Semantics(
              header: true,
              child: ContentText(
                bundle.text(field.promptKey),
                style: TextStyles.label,
              ),
            ),
          ),
          for (final option in field.options)
            ChoiceTile(
              label: bundle.text(option.labelKey),
              selected: answers[field.id] == option.id,
              onTap: () => onDraft({...answers, field.id: option.id}),
            ),
        ],
      ],
    );
  }
}

/// Items the player puts in order: by the buttons, which a screen reader can
/// use, or by dragging the handle.
class OrderList extends StatefulWidget {
  const OrderList({
    super.key,
    required this.items,
    required this.order,
    required this.onChanged,
  });

  /// Id to label.
  final Map<String, String> items;
  final List<String> order;
  final ValueChanged<List<String>> onChanged;

  @override
  State<OrderList> createState() => _OrderListState();
}

class _OrderListState extends State<OrderList> {
  /// Said after a move.
  String? _moved;

  void _move(int from, int to) {
    if (from == to) return;
    final order = [...widget.order];
    final id = order.removeAt(from);
    order.insert(to, id);
    setState(() => _moved = Strings.movedTo(widget.items[id]!, to + 1));
    widget.onChanged(order);
  }

  @override
  Widget build(BuildContext context) {
    final order = widget.order;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          Strings.orderHelp,
          style: TextStyles.small.copyWith(color: AppColors.textMuted),
        ),
        const SizedBox(height: Spacing.sm),
        ReorderableListView.builder(
          shrinkWrap: true,
          physics: const NeverScrollableScrollPhysics(),
          buildDefaultDragHandles: false,
          itemCount: order.length,
          onReorderItem: _move,
          itemBuilder: (context, i) => _row(i, order[i]),
        ),
        if (_moved != null)
          Semantics(
            liveRegion: true,
            child: Text(
              _moved!,
              style: TextStyles.small.copyWith(color: AppColors.turquoise),
            ),
          ),
      ],
    );
  }

  Widget _row(int i, String id) {
    final label = widget.items[id]!;
    return Padding(
      key: ValueKey(id),
      padding: const EdgeInsets.only(bottom: Spacing.sm),
      child: Material(
        color: AppColors.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(Radii.md),
          side: const BorderSide(color: AppColors.outline),
        ),
        child: Row(
          children: [
            ReorderableDragStartListener(
              index: i,
              child: const ExcludeSemantics(
                child: Tooltip(
                  message: Strings.dragHandle,
                  triggerMode: TooltipTriggerMode.manual,
                  child: SizedBox(
                    width: Sizes.touch,
                    height: Sizes.touch * 2,
                    child: Icon(Icons.drag_handle),
                  ),
                ),
              ),
            ),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: Spacing.sm),
                child: MergeSemantics(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(
                        toPersianDigits('${i + 1}'),
                        style: TextStyles.title.copyWith(
                          color: AppColors.amber,
                        ),
                      ),
                      ContentText(label),
                    ],
                  ),
                ),
              ),
            ),
            Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                IconButton(
                  tooltip: Strings.moveItemUp(label),
                  onPressed: i == 0 ? null : () => _move(i, i - 1),
                  icon: const Icon(Icons.keyboard_arrow_up),
                ),
                IconButton(
                  tooltip: Strings.moveItemDown(label),
                  onPressed: i == widget.order.length - 1
                      ? null
                      : () => _move(i, i + 1),
                  icon: const Icon(Icons.keyboard_arrow_down),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
