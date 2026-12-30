/// How one finished run compares with the player's earlier ones (ADR 0003).
library;

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';

sealed class RecordStanding {
  const RecordStanding();
}

/// Higher than every earlier counted run, or the first.
final class NewBest extends RecordStanding {
  const NewBest();
}

/// The earlier run stays the record.
final class EqualToBest extends RecordStanding {
  const EqualToBest();
}

final class BelowBest extends RecordStanding {
  const BelowBest(this.best);
  final int best;
}

final class DoesNotCount extends RecordStanding {
  const DoesNotCount(this.reason);
  final NotCounted reason;
}

/// Recorded under a rubric the case no longer has.
final class OlderRubric extends RecordStanding {
  const OlderRubric();
}

/// It should be in the record and could not be written.
final class NotWritten extends RecordStanding {
  const NotWritten();
}

/// The profile cannot be read.
final class RecordUnavailable extends RecordStanding {
  const RecordUnavailable();
}

RecordStanding standingOf(ProfileView view, Playthrough game) {
  if (view.problem != null) return const RecordUnavailable();
  final at = view.results.indexWhere((r) => r.runId == game.runId);
  if (at < 0) {
    final reason = view.whyNotCounted(game);
    return reason == null ? const NotWritten() : DoesNotCount(reason);
  }
  final run = view.results[at];
  if (run.notCounted case final reason?) return DoesNotCount(reason);
  if (run.rubricSha256 != game.engine.scenario.scoring?.sha256) {
    return const OlderRubric();
  }
  final earlier = PersonalRecord(view.results.take(at), {
    run.caseId: run.rubricSha256!,
  }).best[run.caseId]?.total;
  return switch (earlier) {
    null => const NewBest(),
    final best when run.total! > best => const NewBest(),
    final best when run.total == best => const EqualToBest(),
    final best => BelowBest(best),
  };
}
