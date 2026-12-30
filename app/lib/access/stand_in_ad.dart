/// The mock build's rewarded ad: a screen that says it is not a real one. Only
/// `rewardedAds` makes it, for the mock flavor.
library;

import 'package:detective_billing/detective_billing.dart';
import 'package:material_ui/material_ui.dart';

import '../ui/play/case_view.dart' show isOnTop;
import '../ui/strings.dart';
import '../ui/theme/theme.dart';

class StandInAds implements RewardedAds {
  const StandInAds();

  /// Of the app that shows the ads; `GameApp` sets it.
  static GlobalKey<NavigatorState>? navigator;

  @override
  Future<AdResult> show() async {
    final state = navigator?.currentState;
    if (state == null) return AdResult.unavailable;
    final result = await state.push<AdResult>(
      MaterialPageRoute(
        fullscreenDialog: true,
        builder: (_) => const _StandInAdScreen(),
      ),
    );
    // Back closes it as the close button does.
    return result ?? AdResult.dismissed;
  }
}

class _StandInAdScreen extends StatelessWidget {
  const _StandInAdScreen();

  @override
  Widget build(BuildContext context) {
    // A second tap must not pop the screen below as well.
    void answer(AdResult result) {
      if (isOnTop(context)) Navigator.pop(context, result);
    }

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(Spacing.xl),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: Spacing.lg,
              children: [
                Semantics(
                  header: true,
                  child: const Text(
                    Strings.standInAd,
                    style: TextStyles.title,
                    textAlign: TextAlign.center,
                  ),
                ),
                const Text(
                  Strings.standInAdExplain,
                  textAlign: TextAlign.center,
                ),
                FilledButton(
                  onPressed: () => answer(AdResult.earned),
                  child: const Text(Strings.standInAdFinish),
                ),
                OutlinedButton(
                  onPressed: () => answer(AdResult.dismissed),
                  child: const Text(Strings.standInAdClose),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
