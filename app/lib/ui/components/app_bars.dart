import 'package:material_ui/material_ui.dart';

import '../content_text.dart';
import '../display_text.dart';
import '../theme/theme.dart';
import 'avatar.dart';

/// Title, and in a chat the person's avatar and "last seen" line.
class GameAppBar extends StatelessWidget implements PreferredSizeWidget {
  const GameAppBar({
    super.key,
    required this.title,
    this.subtitle,
    this.showAvatar = false,
    this.actions,
  });

  final String title;
  final String? subtitle;
  final bool showAvatar;
  final List<Widget>? actions;

  @override
  Size get preferredSize => const Size.fromHeight(Sizes.appBar);

  @override
  Widget build(BuildContext context) {
    return AppBar(
      titleSpacing: Navigator.canPop(context) ? 0 : Spacing.lg,
      actions: actions,
      centerTitle: false,
      title: Row(
        children: [
          if (showAvatar) ...[
            Avatar(name: title),
            const SizedBox(width: Spacing.md),
          ],
          Expanded(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                ContentText(title, maxLines: 1),
                if (subtitle != null)
                  ContentText(
                    subtitle!,
                    maxLines: 1,
                    style: TextStyles.caption.copyWith(
                      fontFamily: Fonts.body,
                      color: AppColors.textMuted,
                      wordSpacing: 0,
                    ),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class NavItem {
  const NavItem({required this.icon, required this.label, this.badge = 0});

  final IconData icon;
  final String label;

  /// Number of new things; zero shows nothing.
  final int badge;
}

class GameBottomNav extends StatelessWidget {
  const GameBottomNav({
    super.key,
    required this.items,
    required this.selected,
    required this.onSelected,
  });

  final List<NavItem> items;
  final int selected;
  final ValueChanged<int> onSelected;

  @override
  Widget build(BuildContext context) {
    // Four labels share 320 dp, so their growth stops at 130%.
    return MediaQuery.withClampedTextScaling(
      maxScaleFactor: 1.3,
      child: NavigationBar(
        height: 72,
        backgroundColor: AppColors.surface,
        indicatorColor: AppColors.lapis,
        labelTextStyle: WidgetStateProperty.resolveWith(
          (states) => TextStyles.caption.copyWith(
            fontFamily: Fonts.body,
            color: states.contains(WidgetState.selected)
                ? AppColors.text
                : AppColors.textMuted,
            fontWeight: states.contains(WidgetState.selected)
                ? FontWeight.w700
                : FontWeight.w400,
          ),
        ),
        selectedIndex: selected,
        onDestinationSelected: onSelected,
        destinations: [
          for (final item in items)
            NavigationDestination(
              icon: Badge(
                isLabelVisible: item.badge > 0,
                backgroundColor: AppColors.amber,
                textColor: AppColors.ink,
                label: Text(toPersianDigits('${item.badge}')),
                child: Icon(item.icon),
              ),
              label: item.label,
            ),
        ],
      ),
    );
  }
}
