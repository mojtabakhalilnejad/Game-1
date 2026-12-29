import 'package:material_ui/material_ui.dart';

import '../strings.dart';
import '../theme/theme.dart';

class LoadingState extends StatelessWidget {
  const LoadingState({super.key});

  @override
  Widget build(BuildContext context) {
    return _Centered(
      children: [
        ExcludeSemantics(
          child: MediaQuery.disableAnimationsOf(context)
              ? const Icon(
                  Icons.hourglass_empty,
                  size: 40,
                  color: AppColors.amber,
                )
              : const CircularProgressIndicator(),
        ),
        const Text(Strings.loading, textAlign: TextAlign.center),
      ],
    );
  }
}

class EmptyState extends StatelessWidget {
  const EmptyState({
    super.key,
    required this.icon,
    required this.title,
    required this.message,
  });

  final IconData icon;
  final String title;
  final String message;

  @override
  Widget build(BuildContext context) {
    return _Centered(
      children: [
        Icon(icon, size: 40, color: AppColors.turquoise),
        Semantics(
          header: true,
          child: Text(
            title,
            textAlign: TextAlign.center,
            style: TextStyles.title,
          ),
        ),
        Text(
          message,
          textAlign: TextAlign.center,
          style: TextStyles.small.copyWith(color: AppColors.textMuted),
        ),
      ],
    );
  }
}

class ErrorState extends StatelessWidget {
  const ErrorState({super.key, required this.message, required this.onRetry});

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return _Centered(
      children: [
        const Icon(Icons.error_outline, size: 40, color: AppColors.amber),
        Semantics(
          header: true,
          child: const Text(
            Strings.somethingWrong,
            textAlign: TextAlign.center,
            style: TextStyles.title,
          ),
        ),
        Text(message, textAlign: TextAlign.center),
        OutlinedButton(onPressed: onRetry, child: const Text(Strings.retry)),
      ],
    );
  }
}

/// Centred, and scrollable when large text does not fit.
class _Centered extends StatelessWidget {
  const _Centered({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(Spacing.xl),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          spacing: Spacing.md,
          children: children,
        ),
      ),
    );
  }
}
