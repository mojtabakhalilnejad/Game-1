import 'package:material_ui/material_ui.dart';

import '../theme/theme.dart';

/// First letter of a name on lapis. Decorative: the name is always beside it.
class Avatar extends StatelessWidget {
  const Avatar({super.key, required this.name});

  final String name;

  @override
  Widget build(BuildContext context) {
    return ExcludeSemantics(
      child: CircleAvatar(
        radius: 22,
        backgroundColor: AppColors.lapis,
        foregroundColor: AppColors.text,
        child: Text(
          name.characters.isEmpty ? '' : name.characters.first,
          textScaler: TextScaler.noScaling,
          style: TextStyles.title,
        ),
      ),
    );
  }
}
