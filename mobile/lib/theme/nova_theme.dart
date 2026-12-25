import 'package:flutter/material.dart';

/// Glass intensity levels matching Figma Pengaturan ("Efek kaca").
enum NovaGlassEffect {
  light('Light', 6.0, 0.72),
  medium('Medium', 12.0, 1.0),
  bold('Bold', 20.0, 1.28),
  off('Off', 0.0, 0.0);

  const NovaGlassEffect(this.label, this.baseSigma, this.alphaFactor);

  final String label;
  final double baseSigma;
  final double alphaFactor;

  static NovaGlassEffect fromName(String raw) {
    for (final v in values) {
      if (v.label.toLowerCase() == raw.trim().toLowerCase()) return v;
    }
    return NovaGlassEffect.medium;
  }
}

/// Capsule sizes matching Figma Pengaturan ("Nova Pill -> Ukuran").
enum NovaPillSize {
  kecil('Kecil', 38.0, 14.0),
  sedang('Sedang', 46.0, 16.0),
  besar('Besar', 54.0, 18.0);

  const NovaPillSize(this.label, this.height, this.iconSize);

  final String label;
  final double height;
  final double iconSize;

  static NovaPillSize fromName(String raw) {
    for (final v in values) {
      if (v.label.toLowerCase() == raw.trim().toLowerCase()) return v;
    }
    return NovaPillSize.sedang;
  }
}

/// Visual tokens distilled from Figma Nova Mobile (Dark 01..08 & Light 09).
@immutable
class NovaPalette {
  const NovaPalette({
    required this.isDark,
    required this.glassEffect,
    required this.background,
    required this.textPrimary,
    required this.textSecondary,
    required this.textMuted,
    required this.textDim,
    required this.cardBg,
    required this.cardHighlightBg,
    required this.cardSubtleBg,
    required this.cardBorder,
    required this.cardSpecular,
    required this.cardShadow,
    required this.divider,
    required this.navBarBg,
    required this.navBarBorder,
    required this.navActivePillBg,
    required this.navActiveFg,
    required this.navInactiveFg,
    required this.modalBg,
    required this.modalBorder,
    required this.inputFillBg,
    required this.inputBorder,
    required this.gestureBar,
    required this.orbRim,
    required this.orbGradientColors,
    required this.orbShadow,
    required this.glowTopAlpha,
    required this.glowBottomAlpha,
  });

  final bool isDark;
  final NovaGlassEffect glassEffect;
  final Color background;
  final Color textPrimary;
  final Color textSecondary;
  final Color textMuted;
  final Color textDim;
  final Color cardBg;
  final Color cardHighlightBg;
  final Color cardSubtleBg;
  final Color cardBorder;
  final Color cardSpecular;
  final Color cardShadow;
  final Color divider;
  final Color navBarBg;
  final Color navBarBorder;
  final Color navActivePillBg;
  final Color navActiveFg;
  final Color navInactiveFg;
  final Color modalBg;
  final Color modalBorder;
  final Color inputFillBg;
  final Color inputBorder;
  final Color gestureBar;
  final Color orbRim;
  final List<Color> orbGradientColors;
  final Color orbShadow;
  final double glowTopAlpha;
  final double glowBottomAlpha;

  static const Color accent = Color(0xFF3A46E6);
  static const Color accentFill = Color(0xE03A46E6);
  static const Color accentSolid = Color(0xE63A46E6);
  static const Color accentGlow = Color(0x593B45E5);
  static const Color accentGlowStrong = Color(0x733B45E5);
  static const Color pillDarkBg = Color(0xC70A0C12);
  static const Color progressTrack = Color(0xE6D3E4F2);
  static const Color progressStart = Color(0xFF0B45E0);
  static const Color progressEnd = Color(0xFF2E8AD8);
  static const Color success = Color(0xFF3DD68C);
  static const Color warning = Color(0xFFF5B73D);
  static const Color danger = Color(0xFFFF5C6C);

  double get blurSigma => glassEffect.baseSigma;

  factory NovaPalette.resolve({
    required bool isDark,
    NovaGlassEffect glassEffect = NovaGlassEffect.medium,
  }) {
    final bool glassOff = glassEffect == NovaGlassEffect.off;
    final double f = glassEffect.alphaFactor;

    if (isDark) {
      return NovaPalette(
        isDark: true,
        glassEffect: glassEffect,
        background: const Color(0xFF05060A),
        textPrimary: Colors.white,
        textSecondary: const Color(0xCCFFFFFF),
        textMuted: const Color(0xADFFFFFF),
        textDim: const Color(0x99FFFFFF),
        cardBg: glassOff
            ? const Color(0xFF141824)
            : Color.fromRGBO(255, 255, 255, (0.12 * f).clamp(0.08, 0.20)),
        cardHighlightBg: glassOff
            ? const Color(0xFF191F30)
            : Color.fromRGBO(255, 255, 255, (0.17 * f).clamp(0.11, 0.26)),
        cardSubtleBg: glassOff
            ? const Color(0xFF10131E)
            : Color.fromRGBO(255, 255, 255, (0.06 * f).clamp(0.04, 0.12)),
        cardBorder: glassOff
            ? const Color(0x3DFFFFFF)
            : Color.fromRGBO(255, 255, 255, (0.28 * f).clamp(0.18, 0.42)),
        cardSpecular: const Color(0x59FFFFFF),
        cardShadow: const Color(0x38000000),
        divider: const Color(0x29FFFFFF),
        navBarBg: glassOff
            ? const Color(0xFF1A2133)
            : const Color(0xD81E263D),
        navBarBorder: const Color(0x73FFFFFF),
        navActivePillBg: Colors.white,
        navActiveFg: const Color(0xFF0E131E),
        navInactiveFg: const Color(0xE6E4EBFA),
        modalBg: glassOff
            ? const Color(0xFF141824)
            : const Color(0xEA171E34),
        modalBorder: const Color(0x78FFFFFF),
        inputFillBg: glassOff
            ? const Color(0xFF1E2538)
            : const Color(0x24FFFFFF),
        inputBorder: const Color(0x52FFFFFF),
        gestureBar: const Color(0xCCFFFFFF),
        orbRim: const Color(0x73FFFFFF),
        orbGradientColors: const [
          Color(0x6BFFFFFF),
          Color(0x1AFFFFFF),
          Color(0x33FFFFFF),
        ],
        orbShadow: const Color(0x4D000000),
        glowTopAlpha: 0.50,
        glowBottomAlpha: 0.30,
      );
    }

    return NovaPalette(
      isDark: false,
      glassEffect: glassEffect,
      background: const Color(0xFFF5F6FB),
      textPrimary: const Color(0xFF1B1E24),
      textSecondary: const Color(0xFF3A404B),
      textMuted: const Color(0xFF4A5160),
      textDim: const Color(0x991B1E24),
      cardBg: glassOff
          ? Colors.white
          : Color.fromRGBO(255, 255, 255, (0.68 * f).clamp(0.55, 0.88)),
      cardHighlightBg: glassOff
          ? Colors.white
          : Color.fromRGBO(255, 255, 255, (0.62 * f).clamp(0.50, 0.84)),
      cardSubtleBg: glassOff
          ? const Color(0xFFF0F2FA)
          : Color.fromRGBO(255, 255, 255, (0.48 * f).clamp(0.36, 0.72)),
      cardBorder: glassOff ? const Color(0xFFE3E7F2) : const Color(0xEBFFFFFF),
      cardSpecular: const Color(0xF5FFFFFF),
      cardShadow: const Color(0x14000000),
      divider: const Color(0x1F000000),
      navBarBg: glassOff ? Colors.white : const Color(0xF0FFFFFF),
      navBarBorder: const Color(0xFFFFFFFF),
      navActivePillBg: const Color(0xFF1B1E24),
      navActiveFg: Colors.white,
      navInactiveFg: const Color(0xD9232936),
      modalBg: glassOff ? Colors.white : const Color(0xF4FFFFFF),
      modalBorder: const Color(0xFFFFFFFF),
      inputFillBg: glassOff
          ? const Color(0xFFF0F2FA)
          : const Color(0xB3E9EEF8),
      inputBorder: const Color(0xFFD5DDF0),
      gestureBar: const Color(0xCC1B1E24),
      orbRim: const Color(0xF5FFFFFF),
      orbGradientColors: const [
        Color(0xF7FFFFFF),
        Color(0xB8EEF3FF),
        Color(0xEBFFFFFF),
      ],
      orbShadow: const Color(0x243A46E6),
      glowTopAlpha: 0.30,
      glowBottomAlpha: 0.30,
    );
  }

  ThemeData toMaterialTheme() {
    final Color pickerBg = isDark ? const Color(0xFF161D31) : Colors.white;
    return ThemeData(
      useMaterial3: true,
      fontFamily: 'Inter',
      brightness: isDark ? Brightness.dark : Brightness.light,
      scaffoldBackgroundColor: background,
      colorScheme: isDark
          ? const ColorScheme.dark(
              primary: accent,
              surface: Color(0xFF161D31),
              onPrimary: Colors.white,
              onSurface: Colors.white,
            )
          : const ColorScheme.light(
              primary: accent,
              surface: Color(0xFFF5F6FB),
              onPrimary: Colors.white,
              onSurface: Color(0xFF1B1E24),
            ),
      datePickerTheme: DatePickerThemeData(
        backgroundColor: pickerBg,
        surfaceTintColor: Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(28),
          side: BorderSide(color: modalBorder),
        ),
      ),
      timePickerTheme: TimePickerThemeData(
        backgroundColor: pickerBg,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(28),
          side: BorderSide(color: modalBorder),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: isDark ? const Color(0xEA1E2740) : const Color(0xF01B1E24),
        contentTextStyle: const TextStyle(
          fontFamily: 'Inter',
          fontSize: 13,
          color: Colors.white,
        ),
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(18),
          side: const BorderSide(color: Color(0x47FFFFFF)),
        ),
      ),
    );
  }
}
