/// The sheets around a real ad: consent, then fetching.
library;

import 'dart:async';

import 'package:flutter/gestures.dart' show kDoubleTapTimeout;
import 'package:material_ui/material_ui.dart';

import 'play/case_view.dart' show isOnTop;
import 'strings.dart';
import 'theme/theme.dart';

/// True only for the accept button. Back and a tap outside decline.
Future<bool> askAdConsent(NavigatorState navigator) async =>
    await navigator.push(
      _sheet<bool>(navigator.context, const _ConsentSheet()),
    ) ??
    false;

/// Left by its cancel button or back, not by a stray tap.
ModalBottomSheetRoute<void> adFetchingRoute(BuildContext context) =>
    _sheet<void>(context, const _FetchingSheet(), dismissible: false);

ModalBottomSheetRoute<T> _sheet<T>(
  BuildContext context,
  Widget child, {
  bool dismissible = true,
}) => ModalBottomSheetRoute<T>(
  builder: (_) => child,
  isScrollControlled: true,
  useSafeArea: true,
  isDismissible: dismissible,
  enableDrag: false,
  backgroundColor: AppColors.surface,
  barrierLabel: Strings.close,
  sheetAnimationStyle: MediaQuery.disableAnimationsOf(context)
      ? AnimationStyle.noAnimation
      : null,
);

class _ConsentSheet extends StatefulWidget {
  const _ConsentSheet();

  @override
  State<_ConsentSheet> createState() => _ConsentSheetState();
}

class _ConsentSheetState extends State<_ConsentSheet> {
  /// The second tap of a double tap on the button that opened the sheet must
  /// not agree to anything.
  Timer? _guard;
  final _scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    _guard = Timer(kDoubleTapTimeout, () {});
  }

  @override
  void dispose() {
    _guard?.cancel();
    _scroll.dispose();
    super.dispose();
  }

  void _answer(bool agreed) {
    if (agreed && (_guard?.isActive ?? false)) return;
    // A second tap must not pop the screen below as well.
    if (isOnTop(context)) Navigator.pop(context, agreed);
  }

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.all(Spacing.lg),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: Spacing.sm,
          children: [
            // The text scrolls, with its bar in sight when it has to; both
            // choices stay on screen.
            Flexible(
              child: Scrollbar(
                controller: _scroll,
                thumbVisibility: true,
                child: SingleChildScrollView(
                  controller: _scroll,
                  // Room for the bar, which is on the left here.
                  padding: const EdgeInsetsDirectional.only(end: Spacing.md),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: Spacing.sm,
                    children: [
                      Semantics(
                        header: true,
                        child: const Text(
                          Strings.adConsentTitle,
                          style: TextStyles.title,
                        ),
                      ),
                      const Text(
                        Strings.adConsentIntro,
                        style: TextStyles.small,
                      ),
                      const Text(
                        Strings.adConsentStays,
                        style: TextStyles.small,
                      ),
                      for (final item in const [
                        Strings.adConsentApps,
                        Strings.adConsentModel,
                        Strings.adConsentScreen,
                        Strings.adConsentOperator,
                        Strings.adConsentStore,
                        Strings.adConsentGame,
                        Strings.adConsentNetwork,
                        Strings.adConsentEvents,
                      ])
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          spacing: Spacing.sm,
                          children: [
                            const ExcludeSemantics(
                              child: Text('•', style: TextStyles.small),
                            ),
                            Expanded(
                              child: Text(item, style: TextStyles.small),
                            ),
                          ],
                        ),
                      const Text(
                        Strings.adConsentNotSent,
                        style: TextStyles.small,
                      ),
                      const Text(
                        Strings.adConsentOffline,
                        style: TextStyles.small,
                      ),
                    ],
                  ),
                ),
              ),
            ),
            // No link opener: the address can be read and copied. Outside the
            // scrolling text, so that it is always in sight.
            const Text(Strings.adPrivacyLabel, style: TextStyles.small),
            const SelectableText(
              Strings.adPrivacyUrl,
              textDirection: TextDirection.ltr,
              textAlign: TextAlign.right,
              style: TextStyles.small,
            ),
            FilledButton(
              onPressed: () => _answer(true),
              child: const Text(
                Strings.adConsentAccept,
                textAlign: TextAlign.center,
              ),
            ),
            OutlinedButton(
              onPressed: () => _answer(false),
              child: const Text(Strings.adConsentDecline),
            ),
          ],
        ),
      ),
    );
  }
}

class _FetchingSheet extends StatelessWidget {
  const _FetchingSheet();

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(Spacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: Spacing.md,
          children: [
            Center(
              child: ExcludeSemantics(
                child: MediaQuery.disableAnimationsOf(context)
                    ? const Icon(
                        Icons.hourglass_empty,
                        size: 40,
                        color: AppColors.amber,
                      )
                    : const CircularProgressIndicator(),
              ),
            ),
            Semantics(
              liveRegion: true,
              child: const Text(
                Strings.adFetching,
                textAlign: TextAlign.center,
              ),
            ),
            OutlinedButton(
              onPressed: () {
                if (isOnTop(context)) Navigator.pop(context);
              },
              child: const Text(Strings.cancel),
            ),
          ],
        ),
      ),
    );
  }
}
