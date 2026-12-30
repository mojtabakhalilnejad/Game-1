/// The parsed, checked and immutable form of a case package.
///
/// The closed sets of the schema are sealed classes, so every `switch` over
/// them is checked for exhaustiveness.
library;

// ------------------------------------------------------------------ conditions

sealed class Condition {
  const Condition();
}

final class AllOf extends Condition {
  const AllOf(this.conditions);
  final List<Condition> conditions;
}

final class AnyOf extends Condition {
  const AnyOf(this.conditions);
  final List<Condition> conditions;
}

final class Not extends Condition {
  const Not(this.condition);
  final Condition condition;
}

enum FlagOp { eq, gte, lte }

final class FlagIs extends Condition {
  const FlagIs(this.flag, this.op, this.value);
  final String flag;
  final FlagOp op;

  /// A `bool` or an `int`, matching the flag's declared type.
  final Object value;
}

final class HasEvidence extends Condition {
  const HasEvidence(this.evidence);
  final String evidence;
}

final class PuzzleIsSolved extends Condition {
  const PuzzleIsSolved(this.puzzle);
  final String puzzle;
}

final class Visited extends Condition {
  const Visited(this.node);
  final String node;
}

/// A condition only a score criterion may use. The loader refuses it anywhere
/// else, and play never evaluates one.
sealed class ScoreCondition extends Condition {
  const ScoreCondition();
}

/// The puzzle is solved and got at most [count] wrong answers.
final class WrongAnswersAtMost extends ScoreCondition {
  const WrongAnswersAtMost(this.puzzle, this.count);
  final String puzzle;
  final int count;
}

/// The submitted accusation has these fields right.
final class ReportCorrect extends ScoreCondition {
  const ReportCorrect(this.fields);
  final List<String> fields;
}

// --------------------------------------------------------------------- effects

sealed class Effect {
  const Effect();
}

final class SetFlag extends Effect {
  const SetFlag(this.flag, this.value);
  final String flag;
  final Object value;
}

final class AddToFlag extends Effect {
  const AddToFlag(this.flag, this.by);
  final String flag;
  final int by;
}

final class AddEvidence extends Effect {
  const AddEvidence(this.evidence);
  final String evidence;
}

final class RevealTimeline extends Effect {
  const RevealTimeline(this.entry);
  final String entry;
}

final class UnlockThread extends Effect {
  const UnlockThread(this.thread);
  final String thread;
}

final class EnterChapter extends Effect {
  const EnterChapter(this.chapter);
  final String chapter;
}

// ----------------------------------------------------------------------- nodes

sealed class Node {
  const Node(this.id, this.effects);
  final String id;

  /// Applied every time the node is entered.
  final List<Effect> effects;
}

final class MessageNode extends Node {
  const MessageNode(
    super.id,
    super.effects, {
    required this.thread,
    required this.from,
    required this.textKey,
    required this.next,
    this.asset,
  });
  final String thread;
  final String from;
  final String textKey;
  final String next;
  final String? asset;
}

final class CallNode extends Node {
  const CallNode(
    super.id,
    super.effects, {
    required this.from,
    required this.transcriptKey,
    required this.next,
    this.asset,
  });
  final String from;
  final String transcriptKey;
  final String next;
  final String? asset;
}

final class ChoiceNode extends Node {
  const ChoiceNode(
    super.id,
    super.effects, {
    required this.thread,
    required this.options,
  });
  final String thread;
  final List<ChoiceOption> options;
}

class ChoiceOption {
  const ChoiceOption({
    required this.id,
    required this.textKey,
    required this.next,
    required this.effects,
    required this.once,
    this.when,
  });
  final String id;
  final String textKey;
  final String next;
  final List<Effect> effects;
  final bool once;
  final Condition? when;
}

final class PuzzleNode extends Node {
  const PuzzleNode(super.id, super.effects, {required this.puzzle, this.next});
  final String puzzle;

  /// Null only for accusations, which route through their outcomes.
  final String? next;
}

final class BranchNode extends Node {
  const BranchNode(
    super.id,
    super.effects, {
    required this.cases,
    required this.otherwise,
  });

  /// The first matching case wins.
  final List<BranchCase> cases;

  /// The schema's `else`.
  final String otherwise;
}

class BranchCase {
  const BranchCase(this.when, this.next);
  final Condition when;
  final String next;
}

final class EndingNode extends Node {
  const EndingNode(super.id, super.effects, {required this.ending});
  final String ending;
}

// --------------------------------------------------------------------- puzzles

sealed class Puzzle {
  const Puzzle(this.id, this.promptKey, this.hints, this.onSolve);
  final String id;
  final String promptKey;
  final List<String> hints;

  /// Applied once, the first time the puzzle is solved.
  final List<Effect> onSolve;
}

final class CodePuzzle extends Puzzle {
  const CodePuzzle(
    super.id,
    super.promptKey,
    super.hints,
    super.onSolve, {
    required this.solutions,
    required this.normalizeDigits,
  });
  final List<String> solutions;
  final bool normalizeDigits;
}

final class OrderPuzzle extends Puzzle {
  const OrderPuzzle(
    super.id,
    super.promptKey,
    super.hints,
    super.onSolve, {
    required this.items,
    required this.solution,
  });
  final List<Labelled> items;
  final List<String> solution;
}

final class ContradictionPuzzle extends Puzzle {
  const ContradictionPuzzle(
    super.id,
    super.promptKey,
    super.hints,
    super.onSolve, {
    required this.statementKey,
    required this.character,
    required this.candidates,
    required this.solution,
  });
  final String statementKey;
  final String character;

  /// Evidence ids.
  final List<String> candidates;
  final String solution;
}

final class ImageComparePuzzle extends Puzzle {
  const ImageComparePuzzle(
    super.id,
    super.promptKey,
    super.hints,
    super.onSolve, {
    required this.evidence,
    required this.regions,
    required this.solution,
  });
  final List<String> evidence;
  final List<Labelled> regions;
  final String solution;
}

final class AccusationPuzzle extends Puzzle {
  const AccusationPuzzle(
    super.id,
    super.promptKey,
    super.hints,
    super.onSolve, {
    required this.fields,
    required this.outcomes,
  });
  final List<AccusationField> fields;

  /// First match wins; the last one requires nothing.
  final List<Outcome> outcomes;
}

/// An id with a text key: an order item, a region or an answer option.
class Labelled {
  const Labelled(this.id, this.labelKey);
  final String id;
  final String labelKey;
}

class AccusationField {
  const AccusationField(this.id, this.promptKey, this.options, this.solution);
  final String id;
  final String promptKey;
  final List<Labelled> options;
  final String solution;
}

class Outcome {
  const Outcome(this.requiresCorrect, this.next);
  final List<String> requiresCorrect;
  final String next;
}

// --------------------------------------------------------------------- scoring

/// The optional report card of a case. The points of all criteria add up to
/// [scoreTotal].
class Scoring {
  const Scoring(
    this.version,
    this.sections, {
    required this.sha256,
    this.hintCost,
  });

  /// Null if hints cost nothing.
  final HintCost? hintCost;

  /// Of the canonical form of the package's `scoring` block: object keys
  /// sorted, no spaces. Lowercase hex.
  final String sha256;

  /// Of the rubric itself, so that two scores can be told apart.
  final int version;
  final List<ScoreSection> sections;
}

const scoreTotal = 100;

/// Each revealed hint takes [points] off the total, [max] at most.
class HintCost {
  const HintCost({required this.points, required this.max});
  final int points;
  final int max;
}

class ScoreSection {
  const ScoreSection(this.id, this.titleKey, this.criteria);
  final String id;
  final String titleKey;
  final List<ScoreCriterion> criteria;
}

class ScoreCriterion {
  const ScoreCriterion(
    this.id,
    this.points,
    this.when, {
    this.metKey,
    this.missedKey,
  });
  final String id;
  final int points;
  final Condition when;
  final String? metKey;
  final String? missedKey;
}

// ------------------------------------------------------------------- catalogue

class CaseInfo {
  const CaseInfo({
    required this.id,
    required this.version,
    required this.engineMin,
    required this.engineMaxExclusive,
    required this.titleKey,
    required this.summaryKey,
    required this.theme,
    required this.estimatedMinutes,
    required this.defaultLocale,
    required this.locales,
    required this.productId,
    required this.startChapter,
    required this.startNode,
  });
  final String id;
  final String version;
  final String engineMin;
  final String engineMaxExclusive;
  final String titleKey;
  final String summaryKey;
  final String theme;
  final int estimatedMinutes;
  final String defaultLocale;
  final List<String> locales;

  /// Null for a free case.
  final String? productId;
  final String startChapter;
  final String startNode;
}

class Character {
  const Character({
    required this.id,
    required this.nameKey,
    required this.roleKey,
    required this.isPlayer,
    this.bioKey,
    this.avatar,
  });
  final String id;
  final String nameKey;
  final String roleKey;
  final bool isPlayer;
  final String? bioKey;
  final String? avatar;
}

class Asset {
  const Asset(this.id, this.kind, this.path, this.altKey, this.status);
  final String id;
  final String kind;

  /// Relative to the package; checked not to leave it.
  final String path;
  final String altKey;
  final String status;
}

class Evidence {
  const Evidence(this.id, this.kind, this.titleKey, this.bodyKey, this.asset);
  final String id;
  final String kind;
  final String titleKey;
  final String bodyKey;
  final String? asset;
}

class TimelineEntry {
  const TimelineEntry(this.id, this.order, this.timeKey, this.textKey);
  final String id;
  final int order;
  final String timeKey;
  final String textKey;
}

class Chapter {
  const Chapter(this.id, this.titleKey, this.goalKey);
  final String id;
  final String titleKey;
  final String goalKey;
}

class ChatThread {
  const ChatThread(
    this.id,
    this.titleKey,
    this.characters,
    this.initiallyUnlocked,
  );
  final String id;
  final String titleKey;
  final List<String> characters;
  final bool initiallyUnlocked;
}

class Ending {
  const Ending(this.id, this.kind, this.titleKey, this.textKey);
  final String id;
  final String kind;
  final String titleKey;
  final String textKey;
}

/// A whole case. Maps are keyed by id and keep the package's order.
class Scenario {
  const Scenario({
    required this.info,
    required this.characters,
    required this.assets,
    required this.flags,
    required this.evidence,
    required this.timeline,
    required this.chapters,
    required this.threads,
    required this.nodes,
    required this.puzzles,
    required this.endings,
    this.scoring,
  });
  final CaseInfo info;
  final Map<String, Character> characters;
  final Map<String, Asset> assets;

  /// Flag id to initial value (`bool` or `int`).
  final Map<String, Object> flags;
  final Map<String, Evidence> evidence;
  final Map<String, TimelineEntry> timeline;
  final Map<String, Chapter> chapters;
  final Map<String, ChatThread> threads;
  final Map<String, Node> nodes;
  final Map<String, Puzzle> puzzles;
  final Map<String, Ending> endings;

  /// Null if the case gives no score.
  final Scoring? scoring;
}
