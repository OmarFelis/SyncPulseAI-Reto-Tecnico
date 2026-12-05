import 'package:material_ui/material_ui.dart';

abstract final class AppTheme {
  static const background = Color(0xFF0B0F17);
  static const surface = Color(0xFF131A26);
  static const outline = Color(0xFF293449);
  static const ink = Color(0xFFF0F2FA);
  static const muted = Color(0xFFA5B1C6);
  static const primary = Color(0xFFBEA8FF);
  static const primarySurface = Color(0xFF312453);
  static const success = Color(0xFF56D8AA);
  static const warning = Color(0xFFFFCA76);
  static const danger = Color(0xFFFFA0A8);

  static final dark = ThemeData(
    useMaterial3: true,
    colorScheme: const ColorScheme.dark(
      primary: primary,
      onPrimary: background,
      secondaryContainer: primarySurface,
      onSecondaryContainer: primary,
      surface: surface,
      onSurface: ink,
      onSurfaceVariant: muted,
      outline: outline,
      error: danger,
    ),
    scaffoldBackgroundColor: background,
    dividerColor: outline,
  );
}
