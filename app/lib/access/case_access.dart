/// Which cases may be played, and opening one with a rewarded ad (ADR 0004).
library;

import 'package:detective_billing/detective_billing.dart';
import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:flutter/foundation.dart';

sealed class CaseAccessState {
  const CaseAccessState();
}

final class CaseOpen extends CaseAccessState {
  const CaseOpen({this.stored = true});

  /// False after a watched ad whose unlock could not be written. The case
  /// stays open while the app runs and [CaseAccess.refresh] tries again.
  final bool stored;
}

/// Offer [CaseAccess.watchAd].
final class CaseLocked extends CaseAccessState {
  const CaseLocked();
}

final class CaseShowingAd extends CaseAccessState {
  const CaseShowingAd();
}

enum AccessProblem {
  /// The build's `access.json` is wrong. Only an app update helps.
  badRules,

  /// The unlocks were written by a newer app.
  newerFormat,

  /// The disk could not be read. [CaseAccess.refresh] tries again.
  unreadable,
}

/// Do not play and do not offer an ad.
final class CaseProblem extends CaseAccessState {
  const CaseProblem(this.problem);
  final AccessProblem problem;
}

enum WatchResult {
  /// Watched to the end: the case is open.
  unlocked,
  dismissed,

  /// The player did not agree to the ad.
  declined,
  unavailable,
  failed,

  /// [AdResult.restartNeeded].
  restartNeeded,

  /// Another case's ad is running. No ad was shown.
  busy,

  /// The case is not [CaseLocked]. No ad was shown.
  notLocked,
}

/// One for the whole app. A case once open stays open while it lives.
class CaseAccess extends ChangeNotifier {
  CaseAccess._(this._rules, this._unlocks, this._ads, this._caseIds);

  /// Use the [SaveFiles] the sessions use.
  static Future<CaseAccess> open({
    required AccessRules rules,
    required UnlockFiles unlocks,
    required RewardedAds ads,
    required Iterable<String> caseIds,
  }) async {
    final access = CaseAccess._(rules, unlocks, ads, {...caseIds});
    await access.refresh();
    return access;
  }

  final AccessRules _rules;
  final UnlockFiles _unlocks;
  final RewardedAds _ads;
  final Set<String> _caseIds;

  /// Open cases; false for those whose unlock is still to be written.
  final Map<String, bool> _open = {};
  final Map<String, AccessProblem> _problems = {};
  ({String id, Future<WatchResult> result})? _watching;
  bool _disposed = false;
  bool _restartNeeded = false;

  /// True once an ad said no other can be shown until the app starts again.
  bool get restartNeeded => _restartNeeded;

  CaseAccessState stateOf(String caseId) {
    if (!_caseIds.contains(caseId)) {
      throw ArgumentError.value(caseId, 'caseId', 'not a bundled case');
    }
    if (_rules.error == null && !_rules.locked.contains(caseId)) {
      return const CaseOpen();
    }
    if (_open[caseId] case final stored?) return CaseOpen(stored: stored);
    if (_watching?.id == caseId) return const CaseShowingAd();
    if (_problems[caseId] case final problem?) return CaseProblem(problem);
    return const CaseLocked();
  }

  /// Reads the disk again and writes what is still unwritten. Call when the
  /// case list is shown again.
  Future<void> refresh() async {
    for (final MapEntry(:key, :value) in _open.entries.toList()) {
      if (!value) await _store(key);
    }
    final view = await _unlocks.read();
    for (final id in _caseIds) {
      if (_rules.error == null && !_rules.locked.contains(id)) continue;
      // A played case never locks again, whatever became of the unlock file.
      final played = await _unlocks.saves.hasSave(id);
      if (view.unlocked.containsKey(id) || played == true) {
        _open[id] ??= true;
        _problems.remove(id);
        continue;
      }
      final problem = view.problem == SaveProblem.newerSaveFormat
          ? AccessProblem.newerFormat
          : view.problem != null || played == null
          ? AccessProblem.unreadable
          : _rules.error != null
          ? AccessProblem.badRules
          : null;
      if (problem == null) {
        _problems.remove(id);
      } else {
        _problems[id] = problem;
      }
    }
    _changed();
  }

  /// Shows one ad for a locked case. A second call for the same case while it
  /// runs gives the same future.
  Future<WatchResult> watchAd(String caseId) {
    if (_watching case final watching?) {
      return watching.id == caseId
          ? watching.result
          : Future.value(WatchResult.busy);
    }
    if (stateOf(caseId) is! CaseLocked) {
      return Future.value(WatchResult.notLocked);
    }
    // Set before anything waits, so a second tap finds it.
    final result = Future.microtask(() => _watch(caseId));
    _watching = (id: caseId, result: result);
    _changed();
    return result;
  }

  Future<WatchResult> _watch(String caseId) async {
    try {
      AdResult shown;
      try {
        shown = await _ads.show();
      } catch (_) {
        shown = AdResult.failed;
      }
      switch (shown) {
        case AdResult.earned:
          // A refresh may have found it open meanwhile.
          _open[caseId] = false;
          await _store(caseId);
          return WatchResult.unlocked;
        case AdResult.dismissed:
          return WatchResult.dismissed;
        case AdResult.declined:
          return WatchResult.declined;
        case AdResult.unavailable:
          return WatchResult.unavailable;
        case AdResult.failed:
          return WatchResult.failed;
        case AdResult.restartNeeded:
          _restartNeeded = true;
          return WatchResult.restartNeeded;
      }
    } finally {
      _watching = null;
      _changed();
    }
  }

  Future<void> _store(String caseId) async {
    if (await _unlocks.unlock(caseId, how: rewardedAdKind)) {
      _open[caseId] = true;
    }
  }

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
