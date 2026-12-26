import 'dart:async';
import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme/nova_icons.dart';
import '../theme/nova_theme.dart';

/// Static ambient dark (#05060A) or light (#F5F6FB) backdrop with Figma's two #3A46E6 glows.
/// Deliberately not animated: a repainting full-screen layer forces every glass surface above it
/// to re-blur on every vsync, which drops frames on 120 Hz displays.
class NovaAmbientBackdrop extends StatelessWidget {
  const NovaAmbientBackdrop({
    super.key,
    required this.palette,
    required this.child,
  });

  final NovaPalette palette;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return AnimatedContainer(
      duration: const Duration(milliseconds: 240),
      curve: Curves.easeOutCubic,
      color: palette.background,
      child: Stack(
        fit: StackFit.expand,
        children: [
          RepaintBoundary(
            child: CustomPaint(
              painter: _AmbientGlowPainter(
                topAlpha: palette.glowTopAlpha,
                bottomAlpha: palette.glowBottomAlpha,
                drift: 0.5,
              ),
            ),
          ),
          child,
        ],
      ),
    );
  }
}

class _AmbientGlowPainter extends CustomPainter {
  const _AmbientGlowPainter({
    required this.topAlpha,
    required this.bottomAlpha,
    required this.drift,
  });

  final double topAlpha;
  final double bottomAlpha;
  final double drift;

  @override
  void paint(Canvas canvas, Size size) {
    // Figma Wallpaper 3 (top-right): center ~(w*0.86, h*0.11), #3A46E6
    final Offset topCenter = Offset(
      size.width * (0.94 - drift * 0.06),
      size.height * (0.10 + drift * 0.03),
    );
    final double topRadius = size.width * 0.85;
    final Paint topPaint = Paint()
      ..shader = RadialGradient(
        colors: [
          NovaPalette.accent.withValues(alpha: topAlpha),
          NovaPalette.accent.withValues(alpha: topAlpha * 0.42),
          NovaPalette.accent.withValues(alpha: 0.0),
        ],
        stops: const [0.0, 0.46, 1.0],
      ).createShader(Rect.fromCircle(center: topCenter, radius: topRadius));
    canvas.drawCircle(topCenter, topRadius, topPaint);

    // Figma Wallpaper 2 (bottom-left): center ~(w*0.08, h*0.85), #3A46E6
    final Offset botCenter = Offset(
      size.width * (0.06 + drift * 0.05),
      size.height * (0.86 - drift * 0.03),
    );
    final double botRadius = size.width * 0.78;
    final Paint botPaint = Paint()
      ..shader = RadialGradient(
        colors: [
          NovaPalette.accent.withValues(alpha: bottomAlpha),
          NovaPalette.accent.withValues(alpha: bottomAlpha * 0.36),
          NovaPalette.accent.withValues(alpha: 0.0),
        ],
        stops: const [0.0, 0.48, 1.0],
      ).createShader(Rect.fromCircle(center: botCenter, radius: botRadius));
    canvas.drawCircle(botCenter, botRadius, botPaint);
  }

  @override
  bool shouldRepaint(covariant _AmbientGlowPainter oldDelegate) =>
      oldDelegate.topAlpha != topAlpha ||
      oldDelegate.bottomAlpha != bottomAlpha ||
      (oldDelegate.drift - drift).abs() > 0.004;
}

/// Tactile bouncy spring press feedback for cards, buttons, and icons.
class BouncyTap extends StatefulWidget {
  const BouncyTap({
    super.key,
    required this.child,
    this.onTap,
    this.pressedScale = 0.96,
    this.haptic = true,
  });

  final Widget child;
  final VoidCallback? onTap;
  final double pressedScale;
  final bool haptic;

  @override
  State<BouncyTap> createState() => _BouncyTapState();
}

class _BouncyTapState extends State<BouncyTap> {
  bool _pressed = false;

  @override
  Widget build(BuildContext context) {
    if (widget.onTap == null) return widget.child;
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTapDown: (_) => setState(() => _pressed = true),
      onTapCancel: () => setState(() => _pressed = false),
      onTapUp: (_) => setState(() => _pressed = false),
      onTap: () {
        if (widget.haptic) HapticFeedback.selectionClick();
        widget.onTap?.call();
      },
      child: AnimatedScale(
        scale: _pressed ? widget.pressedScale : 1.0,
        duration: Duration(milliseconds: _pressed ? 110 : 320),
        curve: _pressed ? Curves.easeOutCubic : Curves.easeOutBack,
        child: widget.child,
      ),
    );
  }
}

/// Authentic Liquid Glass surface with Gaussian backdrop blur, top specular rim sheen, and elevation shadow.
class LiquidGlassSurface extends StatelessWidget {
  const LiquidGlassSurface({
    super.key,
    required this.palette,
    required this.child,
    this.borderRadius = 24.0,
    this.padding,
    this.highlight = false,
    this.subtle = false,
    this.customBg,
    this.customBorder,
    this.customShadow,
    this.blurMultiplier = 1.0,
    this.backdropBlur = false,
  });

  final NovaPalette palette;
  final Widget child;
  final double borderRadius;
  final EdgeInsetsGeometry? padding;
  final bool highlight;
  final bool subtle;
  final Color? customBg;
  final Color? customBorder;
  final List<BoxShadow>? customShadow;
  final double blurMultiplier;

  /// Only enable real backdrop blur for the few floating surfaces that sit above
  /// moving content (bottom nav, sheets, floating pill). Blurring every card in a
  /// scrolling list is the main source of jank on high-refresh displays.
  final bool backdropBlur;

  @override
  Widget build(BuildContext context) {
    final BorderRadius br = BorderRadius.circular(borderRadius);
    final double sigma = backdropBlur
        ? (palette.blurSigma * blurMultiplier).clamp(0.0, 12.0)
        : 0.0;
    final Color bg =
        customBg ??
        (highlight
            ? palette.cardHighlightBg
            : (subtle ? palette.cardSubtleBg : palette.cardBg));
    final Color borderCol = customBorder ?? palette.cardBorder;
    final List<BoxShadow> shadows =
        customShadow ??
        [
          BoxShadow(
            color: palette.cardShadow,
            blurRadius: 12,
            offset: const Offset(0, 4),
          ),
        ];

    Widget glassBody = CustomPaint(
      foregroundPainter: palette.glassEffect == NovaGlassEffect.off
          ? null
          : _SpecularRimPainter(
              borderRadius: borderRadius,
              specularColor: palette.cardSpecular,
            ),
      child: Container(
        decoration: BoxDecoration(
          borderRadius: br,
          color: bg,
          gradient: palette.glassEffect == NovaGlassEffect.off
              ? null
              : LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [
                    Colors.white.withValues(alpha: palette.isDark ? 0.06 : 0.24),
                    Colors.transparent,
                    NovaPalette.accent.withValues(
                      alpha: palette.isDark ? 0.035 : 0.02,
                    ),
                  ],
                ),
          border: Border.all(color: borderCol, width: 1.0),
        ),
        padding: padding,
        child: child,
      ),
    );

    if (sigma > 0) {
      glassBody = BackdropFilter(
        filter: ImageFilter.blur(sigmaX: sigma, sigmaY: sigma),
        child: glassBody,
      );
    }

    final Widget decorated = DecoratedBox(
      decoration: BoxDecoration(borderRadius: br, boxShadow: shadows),
      child: glassBody,
    );
    if (sigma <= 0) return decorated;
    return DecoratedBox(
      decoration: BoxDecoration(borderRadius: br, boxShadow: shadows),
      child: ClipRRect(borderRadius: br, child: glassBody),
    );
  }
}

class _SpecularRimPainter extends CustomPainter {
  const _SpecularRimPainter({
    required this.borderRadius,
    required this.specularColor,
  });

  final double borderRadius;
  final Color specularColor;

  @override
  void paint(Canvas canvas, Size size) {
    final RRect rr = RRect.fromRectAndRadius(
      Offset.zero & size,
      Radius.circular(borderRadius),
    );
    final Paint rim = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.15
      ..shader = LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [
          specularColor,
          specularColor.withValues(alpha: 0.14),
          Colors.transparent,
        ],
        stops: const [0.0, 0.22, 0.55],
      ).createShader(Offset.zero & size);
    canvas.drawRRect(rr.deflate(0.6), rim);
  }

  @override
  bool shouldRepaint(covariant _SpecularRimPainter old) =>
      old.borderRadius != borderRadius || old.specularColor != specularColor;
}

/// 1px hairline divider matching Figma's `Pemisah` (`#FFFFFF29` dark / `#0000001F` light).
class NovaDivider extends StatelessWidget {
  const NovaDivider({super.key, required this.palette});

  final NovaPalette palette;

  @override
  Widget build(BuildContext context) {
    return Container(height: 1, width: double.infinity, color: palette.divider);
  }
}

/// Circular 36x36 glass icon container (`rounded-[18px]`).
class NovaIconCircle extends StatelessWidget {
  const NovaIconCircle({
    super.key,
    required this.palette,
    required this.iconKey,
    this.size = 36,
    this.iconSize = 17,
    this.iconColor,
  });

  final NovaPalette palette;
  final String iconKey;
  final double size;
  final double iconSize;
  final Color? iconColor;

  @override
  Widget build(BuildContext context) {
    return LiquidGlassSurface(
      palette: palette,
      borderRadius: size / 2,
      customShadow: const [],
      blurMultiplier: 0.75,
      child: SizedBox(
        width: size,
        height: size,
        child: Center(
          child: NovaSvgIcon(
            iconKey,
            size: iconSize,
            color: iconColor ?? palette.textPrimary,
          ),
        ),
      ),
    );
  }
}

/// Circular 30x30 chevron pill (`Penampung chevron`).
class NovaChevronCircle extends StatelessWidget {
  const NovaChevronCircle({super.key, required this.palette});

  final NovaPalette palette;

  @override
  Widget build(BuildContext context) {
    return LiquidGlassSurface(
      palette: palette,
      borderRadius: 15,
      blurMultiplier: 0.5,
      customShadow: const [],
      child: SizedBox(
        width: 30,
        height: 30,
        child: Center(
          child: NovaSvgIcon(
            'chev',
            size: 16,
            color: palette.textPrimary,
          ),
        ),
      ),
    );
  }
}

/// Circular 40x40 back or close glass icon button (`Penampung back` / `close`).
class NovaCircleIconButton extends StatelessWidget {
  const NovaCircleIconButton({
    super.key,
    required this.palette,
    required this.iconKey,
    required this.onTap,
    this.size = 40,
  });

  final NovaPalette palette;
  final String iconKey;
  final VoidCallback onTap;
  final double size;

  @override
  Widget build(BuildContext context) {
    return BouncyTap(
      onTap: onTap,
      pressedScale: 0.90,
      child: LiquidGlassSurface(
        palette: palette,
        borderRadius: size / 2,
        customBg: palette.isDark
            ? const Color(0x24FFFFFF)
            : const Color(0xA6FFFFFF),
        child: SizedBox(
          width: size,
          height: size,
          child: Center(
            child: NovaSvgIcon(
              iconKey,
              size: 20,
              color: palette.textPrimary,
            ),
          ),
        ),
      ),
    );
  }
}

/// Electric-blue primary pill button (`height: 48`, `radius: 24`, `#3A46E6E0` + glow).
class NovaPrimaryPillButton extends StatelessWidget {
  const NovaPrimaryPillButton({
    super.key,
    required this.label,
    required this.onTap,
    this.iconKey,
    this.height = 48,
    this.busy = false,
  });

  final String label;
  final VoidCallback? onTap;
  final String? iconKey;
  final double height;
  final bool busy;

  @override
  Widget build(BuildContext context) {
    return BouncyTap(
      onTap: busy ? null : onTap,
      child: Container(
        height: height,
        width: double.infinity,
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(height / 2),
          color: NovaPalette.accentFill,
          border: Border.all(color: const Color(0x66FFFFFF), width: 1.0),
          boxShadow: const [
            BoxShadow(
              color: NovaPalette.accentGlow,
              blurRadius: 18,
              offset: Offset(0, 6),
            ),
          ],
        ),
        child: CustomPaint(
          foregroundPainter: _SpecularRimPainter(
            borderRadius: height / 2,
            specularColor: const Color(0x66FFFFFF),
          ),
          child: Center(
            child: busy
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(
                      strokeWidth: 2.2,
                      valueColor: AlwaysStoppedAnimation<Color>(Colors.white),
                    ),
                  )
                : Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 14),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (iconKey != null) ...[
                          NovaSvgIcon(iconKey!, size: 18, color: Colors.white),
                          const SizedBox(width: 9),
                        ],
                        Flexible(
                          child: Text(
                            label,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w600,
                              color: Colors.white,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
          ),
        ),
      ),
    );
  }
}

/// Secondary frosted glass pill button (`height: 48`, `radius: 24`).
class NovaSecondaryPillButton extends StatelessWidget {
  const NovaSecondaryPillButton({
    super.key,
    required this.palette,
    required this.label,
    required this.onTap,
    this.iconKey,
    this.height = 48,
  });

  final NovaPalette palette;
  final String label;
  final VoidCallback onTap;
  final String? iconKey;
  final double height;

  @override
  Widget build(BuildContext context) {
    return BouncyTap(
      onTap: onTap,
      child: LiquidGlassSurface(
        palette: palette,
        borderRadius: height / 2,
        child: SizedBox(
          height: height,
          width: double.infinity,
          child: Center(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (iconKey != null) ...[
                    NovaSvgIcon(iconKey!, size: 18, color: palette.textPrimary),
                    const SizedBox(width: 9),
                  ],
                  Flexible(
                    child: Text(
                      label,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w600,
                        color: palette.textPrimary,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Glowing blue capsule status badge (`Desktop Online`, `Mendengarkan`).
class NovaStatusBadge extends StatelessWidget {
  const NovaStatusBadge({
    super.key,
    required this.label,
    this.active = true,
    this.onTap,
    required this.palette,
  });

  final String label;
  final bool active;
  final VoidCallback? onTap;
  final NovaPalette palette;

  @override
  Widget build(BuildContext context) {
    return BouncyTap(
      onTap: onTap,
      pressedScale: 0.94,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 280),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(14),
          color: active ? NovaPalette.accentFill : palette.cardBg,
          border: Border.all(
            color: active ? const Color(0x66FFFFFF) : palette.cardBorder,
          ),
          boxShadow: active
              ? const [
                  BoxShadow(
                    color: NovaPalette.accentGlow,
                    blurRadius: 18,
                    offset: Offset(0, 6),
                  ),
                ]
              : const [],
        ),
        child: Text(
          label,
          style: TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w500,
            color: active ? Colors.white : palette.textSecondary,
          ),
        ),
      ),
    );
  }
}

/// Circular Liquid Glass Orb (`Bola kaca Nova` on Masuk 216, Beranda 112, Voice 232) with bouncy reaction.
class NovaBouncyOrb extends StatefulWidget {
  const NovaBouncyOrb({
    super.key,
    required this.palette,
    required this.size,
    this.labelText,
    this.iconKey,
    this.isListening = false,
    this.showWaveform = false,
    this.onTap,
  });

  final NovaPalette palette;
  final double size;
  final String? labelText;
  final String? iconKey;
  final bool isListening;
  final bool showWaveform;
  final VoidCallback? onTap;

  @override
  State<NovaBouncyOrb> createState() => _NovaBouncyOrbState();
}

class _NovaBouncyOrbState extends State<NovaBouncyOrb>
    with SingleTickerProviderStateMixin {
  late final AnimationController _pulseCtrl = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1800),
  );

  @override
  void initState() {
    super.initState();
    _syncPulse();
  }

  @override
  void didUpdateWidget(covariant NovaBouncyOrb oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.isListening != widget.isListening) {
      _syncPulse();
    }
  }

  void _syncPulse() {
    if (widget.isListening) {
      _pulseCtrl.repeat(reverse: true);
    } else {
      _pulseCtrl.stop();
      _pulseCtrl.value = 0.0;
    }
  }

  @override
  void dispose() {
    _pulseCtrl.dispose();
    super.dispose();
  }

  Widget _buildOrb(double wave) {
    final double breathe = widget.isListening
        ? 1.0 + 0.025 * math.sin(wave * math.pi)
        : 1.0;
    return Transform.scale(
      scale: breathe,
      child: Container(
        width: widget.size,
        height: widget.size,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          boxShadow: [
            BoxShadow(
              color: widget.isListening
                  ? NovaPalette.accent.withValues(alpha: 0.45 + wave * 0.2)
                  : widget.palette.orbShadow,
              blurRadius: widget.isListening ? 28 : 24,
              offset: Offset(0, widget.isListening ? 6 : 16),
            ),
          ],
        ),
        // No BackdropFilter here: the orb lives inside scrolling lists, and a
        // moving backdrop blur re-rasterises its whole clip every frame.
        child: ClipOval(
          child: Container(
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              gradient: LinearGradient(
                begin: const Alignment(-0.8, -0.9),
                end: const Alignment(0.8, 0.9),
                colors: widget.palette.orbGradientColors,
                stops: const [0.0, 0.39, 0.72],
              ),
              border: Border.all(
                color: widget.palette.orbRim,
                width: 1.5,
              ),
            ),
            child: CustomPaint(
              foregroundPainter: _OrbCausticPainter(
                isDark: widget.palette.isDark,
              ),
              child: Center(
                child: widget.showWaveform
                    ? _OrbWaveformBars(
                        phase: wave,
                        active: widget.isListening,
                        color: widget.palette.isDark
                            ? Colors.white
                            : const Color(0xFF1B1E24),
                      )
                    : widget.labelText != null
                    ? Text(
                        widget.labelText!,
                        style: TextStyle(
                          fontSize: widget.size * 0.24,
                          fontWeight: FontWeight.w600,
                          letterSpacing: -2.16,
                          color: widget.palette.textPrimary,
                        ),
                      )
                    : NovaSvgIcon(
                        widget.iconKey ?? 'mic_orb',
                        size: widget.size * 0.32,
                        color: widget.palette.isDark
                            ? Colors.white
                            : const Color(0xFF1B1E24),
                      ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return BouncyTap(
      onTap: widget.onTap,
      pressedScale: 0.92,
      child: widget.isListening
          ? AnimatedBuilder(
              animation: _pulseCtrl,
              builder: (context, _) => _buildOrb(_pulseCtrl.value),
            )
          : _buildOrb(0.0),
    );
  }
}

class _OrbCausticPainter extends CustomPainter {
  const _OrbCausticPainter({required this.isDark});
  final bool isDark;

  @override
  void paint(Canvas canvas, Size size) {
    final Rect r = Offset.zero & size;
    final Paint topRim = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.6
      ..shader = LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [
          Colors.white.withValues(alpha: isDark ? 0.56 : 0.90),
          Colors.white.withValues(alpha: 0.0),
        ],
        stops: const [0.0, 0.38],
      ).createShader(r);
    canvas.drawOval(r.deflate(2.0), topRim);
  }

  @override
  bool shouldRepaint(covariant _OrbCausticPainter old) => old.isDark != isDark;
}

class _OrbWaveformBars extends StatelessWidget {
  const _OrbWaveformBars({
    required this.phase,
    required this.active,
    required this.color,
  });

  final double phase;
  final bool active;
  final Color color;

  static const List<double> _baseHeights = [18, 34, 60, 92, 46, 76, 28, 50, 20];

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        for (int i = 0; i < _baseHeights.length; i++) ...[
          if (i > 0) const SizedBox(width: 6),
          Container(
            width: 7,
            height: active
                ? (_baseHeights[i] *
                          (0.55 +
                              0.45 *
                                  math.sin(phase * math.pi * 2 + i * 0.72).abs()))
                      .clamp(14.0, 98.0)
                : (_baseHeights[i] * 0.36).clamp(12.0, 42.0),
            decoration: BoxDecoration(
              color: color,
              borderRadius: BorderRadius.circular(4),
            ),
          ),
        ],
      ],
    );
  }
}

/// Interactive finger-draggable & bouncy segmented pill slider (`Light|Medium|Bold|Off`, `Kecil|Sedang|Besar`).
class LiquidSegmentedSlider<T> extends StatefulWidget {
  const LiquidSegmentedSlider({
    super.key,
    required this.palette,
    required this.options,
    required this.selected,
    required this.labelBuilder,
    required this.onChanged,
  });

  final NovaPalette palette;
  final List<T> options;
  final T selected;
  final String Function(T) labelBuilder;
  final ValueChanged<T> onChanged;

  @override
  State<LiquidSegmentedSlider<T>> createState() =>
      _LiquidSegmentedSliderState<T>();
}

class _LiquidSegmentedSliderState<T> extends State<LiquidSegmentedSlider<T>>
    with SingleTickerProviderStateMixin {
  late final AnimationController _animCtrl = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 380),
  );
  late Animation<double> _posAnim;
  double _currentPos = 0.0;
  bool _dragging = false;

  int get _selectedIndex =>
      math.max(0, widget.options.indexOf(widget.selected));

  @override
  void initState() {
    super.initState();
    _currentPos = _selectedIndex.toDouble();
    _lastTarget = _currentPos;
    _posAnim = AlwaysStoppedAnimation<double>(_currentPos);
  }

  @override
  void didUpdateWidget(covariant LiquidSegmentedSlider<T> oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!_dragging && oldWidget.selected != widget.selected) {
      _animateTo(_selectedIndex.toDouble());
    }
  }

  double _lastTarget = 0.0;

  void _animateTo(double target) {
    if ((_lastTarget - target).abs() < 0.001 && _animCtrl.isAnimating) {
      return;
    }
    _lastTarget = target;
    _posAnim = Tween<double>(begin: _currentPos, end: target).animate(
      CurvedAnimation(parent: _animCtrl, curve: Curves.easeOutBack),
    );
    _animCtrl
      ..reset()
      ..forward();
  }

  @override
  void dispose() {
    _animCtrl.dispose();
    super.dispose();
  }

  void _handleDrag(double localDx, double maxWidth) {
    final int count = widget.options.length;
    if (count <= 1 || maxWidth <= 0) return;
    final double segW = maxWidth / count;
    final double clamped =
        ((localDx - segW * 0.5) / segW).clamp(0.0, (count - 1).toDouble());
    setState(() {
      _dragging = true;
      _currentPos = clamped;
    });
  }

  void _finishDrag() {
    final int targetIdx = _currentPos.round().clamp(
      0,
      widget.options.length - 1,
    );
    setState(() => _dragging = false);
    _animateTo(targetIdx.toDouble());
    if (widget.options[targetIdx] != widget.selected) {
      HapticFeedback.selectionClick();
      widget.onChanged(widget.options[targetIdx]);
    }
  }

  @override
  Widget build(BuildContext context) {
    final int count = widget.options.length;
    return LiquidGlassSurface(
      palette: widget.palette,
      borderRadius: 20,
      subtle: true,
      blurMultiplier: 0.5,
      customShadow: const [],
      padding: const EdgeInsets.all(3),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final double trackW = constraints.maxWidth;
          final double itemW = trackW / count;
          return GestureDetector(
            behavior: HitTestBehavior.opaque,
            onHorizontalDragStart: (d) =>
                _handleDrag(d.localPosition.dx, trackW),
            onHorizontalDragUpdate: (d) =>
                _handleDrag(d.localPosition.dx, trackW),
            onHorizontalDragEnd: (_) => _finishDrag(),
            onHorizontalDragCancel: _finishDrag,
            child: SizedBox(
              height: 36,
              child: AnimatedBuilder(
                animation: _animCtrl,
                builder: (context, _) {
                  if (!_dragging && _animCtrl.isAnimating) {
                    _currentPos = _posAnim.value;
                  } else if (!_dragging && !_animCtrl.isCompleted) {
                    _currentPos = _selectedIndex.toDouble();
                  } else if (!_dragging) {
                    _currentPos = _posAnim.value;
                  }
                  final double leftPx = (_currentPos * itemW).clamp(
                    0.0,
                    math.max(0.0, trackW - itemW),
                  );
                  return Stack(
                    children: [
                      Positioned(
                        left: leftPx,
                        top: 0,
                        bottom: 0,
                        width: itemW,
                        child: AnimatedScale(
                          scale: _dragging ? 0.96 : 1.0,
                          duration: const Duration(milliseconds: 140),
                          child: Container(
                            decoration: BoxDecoration(
                              borderRadius: BorderRadius.circular(17.0),
                              color: NovaPalette.accentSolid,
                              border: Border.all(
                                color: const Color(0x66FFFFFF),
                              ),
                              boxShadow: const [
                                BoxShadow(
                                  color: NovaPalette.accentGlow,
                                  blurRadius: 16,
                                  offset: Offset(0, 5),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          for (int i = 0; i < count; i++)
                            Expanded(
                              child: GestureDetector(
                                behavior: HitTestBehavior.opaque,
                                onTap: () {
                                  HapticFeedback.selectionClick();
                                  _animateTo(i.toDouble());
                                  if (widget.options[i] != widget.selected) {
                                    widget.onChanged(widget.options[i]);
                                  }
                                },
                                child: Center(
                                  child: AnimatedDefaultTextStyle(
                                    duration: const Duration(milliseconds: 220),
                                    style: TextStyle(
                                      fontFamily: 'Inter',
                                      fontSize: 13,
                                      fontWeight:
                                          _currentPos.round() == i
                                              ? FontWeight.w600
                                              : FontWeight.w500,
                                      color: _currentPos.round() == i
                                          ? Colors.white
                                          : widget.palette.textSecondary,
                                    ),
                                    child: Text(
                                      widget.labelBuilder(widget.options[i]),
                                      textAlign: TextAlign.center,
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                  ),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ],
                  );
                },
              ),
            ),
          );
        },
      ),
    );
  }
}

/// Floating Liquid Glass Bottom Navigation Capsule (`Tab utama`, height 64, radius 32)
/// with bouncy sliding indicator and horizontal swipe/drag scrubbing synchronized with PageView.
class LiquidFloatingBottomNav extends StatefulWidget {
  const LiquidFloatingBottomNav({
    super.key,
    required this.palette,
    required this.currentIndex,
    required this.pageOffset,
    this.pageOffsetListenable,
    required this.onSelectTab,
  });

  final NovaPalette palette;
  final int currentIndex;
  final double pageOffset;

  /// Optional live page offset so horizontal swipes can move the indicator
  /// without rebuilding the whole shell on every scroll frame.
  final ValueListenable<double>? pageOffsetListenable;
  final ValueChanged<int> onSelectTab;

  static const List<({String label, String icon, String activeIcon})> items = [
    (label: 'Beranda', icon: 'home', activeIcon: 'home_active'),
    (label: 'Tugas', icon: 'tasks', activeIcon: 'tasks_active'),
    (label: 'Mode', icon: 'modes', activeIcon: 'modes_active'),
    (label: 'Pengaturan', icon: 'settings', activeIcon: 'settings_active'),
  ];

  @override
  State<LiquidFloatingBottomNav> createState() =>
      _LiquidFloatingBottomNavState();
}

class _LiquidFloatingBottomNavState extends State<LiquidFloatingBottomNav>
    with SingleTickerProviderStateMixin {
  late final AnimationController _bounceCtrl = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 440),
  );
  late Animation<double> _pillPosAnim;
  double _visualPos = 0.0;
  bool _dragging = false;
  double _dragPos = 0.0;
  double _stretch = 1.0;

  @override
  void initState() {
    super.initState();
    _visualPos = widget.currentIndex.toDouble();
    _pillPosAnim = AlwaysStoppedAnimation<double>(_visualPos);
  }

  @override
  void didUpdateWidget(covariant LiquidFloatingBottomNav oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.currentIndex != widget.currentIndex &&
        !_dragging &&
        widget.pageOffsetListenable == null) {
      _pillPosAnim = Tween<double>(
        begin: _visualPos,
        end: widget.currentIndex.toDouble(),
      ).animate(
        CurvedAnimation(parent: _bounceCtrl, curve: Curves.easeOutBack),
      );
      _bounceCtrl.forward(from: 0.0);
    }
  }

  @override
  void dispose() {
    _bounceCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final int count = LiquidFloatingBottomNav.items.length;
    return RepaintBoundary(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            LiquidGlassSurface(
              palette: widget.palette,
              borderRadius: 32,
              backdropBlur: true,
              blurMultiplier: 0.85,
            customBg: widget.palette.navBarBg,
            customBorder: widget.palette.navBarBorder,
            customShadow: [
              BoxShadow(
                color: Colors.black.withValues(
                  alpha: widget.palette.isDark ? 0.52 : 0.14,
                ),
                blurRadius: 32,
                offset: const Offset(0, 12),
              ),
              BoxShadow(
                color: Colors.white.withValues(
                  alpha: widget.palette.isDark ? 0.08 : 0.35,
                ),
                blurRadius: 1,
                spreadRadius: 0.5,
              ),
            ],
            padding: const EdgeInsets.all(8),
            child: LayoutBuilder(
              builder: (context, constraints) {
                final double innerW = constraints.maxWidth;
                final double itemW = innerW / count;
                return GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onHorizontalDragStart: (d) {
                    setState(() {
                      _dragging = true;
                      _stretch = 0.94;
                      _dragPos = ((d.localPosition.dx - itemW * 0.5) / itemW)
                          .clamp(0.0, (count - 1).toDouble());
                    });
                  },
                  onHorizontalDragUpdate: (d) {
                    setState(() {
                      _dragPos = ((d.localPosition.dx - itemW * 0.5) / itemW)
                          .clamp(0.0, (count - 1).toDouble());
                    });
                  },
                  onHorizontalDragEnd: (_) {
                    final int target = _dragPos.round().clamp(0, count - 1);
                    setState(() {
                      _visualPos = _dragPos;
                      _dragging = false;
                      _stretch = 1.0;
                    });
                    HapticFeedback.selectionClick();
                    widget.onSelectTab(target);
                  },
                  onHorizontalDragCancel: () {
                    setState(() {
                      _dragging = false;
                      _stretch = 1.0;
                    });
                  },
                  child: SizedBox(
                    height: 48,
                    child: AnimatedBuilder(
                      animation: widget.pageOffsetListenable == null
                          ? _bounceCtrl
                          : Listenable.merge([
                              _bounceCtrl,
                              widget.pageOffsetListenable!,
                            ]),
                      builder: (context, _) {
                        final double liveOffset =
                            widget.pageOffsetListenable?.value ??
                            widget.pageOffset;
                        if (_dragging) {
                          _visualPos = _dragPos;
                        } else if (_bounceCtrl.isAnimating) {
                          _visualPos = _pillPosAnim.value;
                        } else {
                          _visualPos = liveOffset.clamp(
                            0.0,
                            (count - 1).toDouble(),
                          );
                        }
                        final double clamped = _visualPos.clamp(
                          -0.08,
                          (count - 1) + 0.08,
                        );
                        final double pillLeft = (clamped * itemW).clamp(
                          0.0,
                          math.max(0.0, innerW - itemW),
                        );
                        final double t = _bounceCtrl.value;
                        final double elasticScale = _bounceCtrl.isAnimating
                            ? 1.0 + 0.06 * math.sin(t * math.pi)
                            : 1.0;
                        return Stack(
                          children: [
                            Transform.translate(
                              offset: Offset(pillLeft, 0),
                              child: SizedBox(
                                width: itemW,
                                height: 48,
                                child: Transform.scale(
                                  scaleX: _dragging ? 1.05 : elasticScale,
                                  scaleY: _dragging ? _stretch : 1.0,
                                  child: DecoratedBox(
                                    decoration: BoxDecoration(
                                      color: widget.palette.navActivePillBg,
                                      borderRadius: BorderRadius.circular(24),
                                      boxShadow: [
                                        BoxShadow(
                                          color: Colors.black.withValues(
                                            alpha: 0.14,
                                          ),
                                          blurRadius: 8,
                                          offset: const Offset(0, 2),
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                              ),
                            ),
                            Row(
                              children: [
                                for (int i = 0; i < count; i++)
                                  Expanded(
                                    child: _NavBarItem(
                                      item: LiquidFloatingBottomNav.items[i],
                                      selected: _visualPos.round().clamp(0, count - 1) == i,
                                      palette: widget.palette,
                                      onTap: () {
                                        HapticFeedback.selectionClick();
                                        widget.onSelectTab(i);
                                      },
                                    ),
                                  ),
                              ],
                            ),
                          ],
                        );
                      },
                    ),
                  ),
                );
              },
            ),
          ),
          // Clean floating clearance above the OS system gesture indicator (avoids double bar on Android)
          const SizedBox(height: 12),
          ],
        ),
      ),
    );
  }
}

class _NavBarItem extends StatelessWidget {
  const _NavBarItem({
    required this.item,
    required this.selected,
    required this.palette,
    required this.onTap,
  });

  final ({String label, String icon, String activeIcon}) item;
  final bool selected;
  final NovaPalette palette;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final Color fg = selected ? palette.navActiveFg : palette.navInactiveFg;
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: onTap,
      child: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            AnimatedScale(
              scale: selected ? 1.06 : 1.0,
              duration: const Duration(milliseconds: 280),
              curve: Curves.easeOutBack,
              child: NovaSvgIcon(
                selected ? item.activeIcon : item.icon,
                size: 21,
                color: fg,
              ),
            ),
            const SizedBox(height: 2),
            Text(
              item.label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 11,
                height: 1.2,
                fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
                color: fg,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Interactive bouncy Liquid Glass toggle switch (`Sakelar`).
class LiquidToggleSwitch extends StatelessWidget {
  const LiquidToggleSwitch({
    super.key,
    required this.value,
    required this.onChanged,
    required this.palette,
    this.compact = false,
  });

  final bool value;
  final ValueChanged<bool> onChanged;
  final NovaPalette palette;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final double w = compact ? 37 : 46;
    final double h = compact ? 22 : 26;
    final double knob = compact ? 16 : 20;
    return GestureDetector(
      onTap: () {
        HapticFeedback.selectionClick();
        onChanged(!value);
      },
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 260),
        curve: Curves.easeOutCubic,
        width: w,
        height: h,
        padding: const EdgeInsets.all(3),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(h / 2),
          color: value ? NovaPalette.accentFill : palette.cardBg,
          border: Border.all(
            color: value ? const Color(0x80FFFFFF) : palette.cardBorder,
          ),
          boxShadow: value
              ? const [
                  BoxShadow(
                    color: NovaPalette.accentGlow,
                    blurRadius: 12,
                    offset: Offset(0, 3),
                  ),
                ]
              : const [],
        ),
        child: AnimatedAlign(
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeOutBack,
          alignment: value ? Alignment.centerRight : Alignment.centerLeft,
          child: Container(
            width: knob,
            height: knob,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: Colors.white,
              boxShadow: [
                BoxShadow(
                  color: Colors.black.withValues(alpha: 0.22),
                  blurRadius: 4,
                  offset: const Offset(0, 2),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Gradient progress slider bar matching Figma `04 · Tugas` (`#D3E4F2E6` track -> `#0B45E0`..`#2E8AD8`).
class LiquidProgressBar extends StatelessWidget {
  const LiquidProgressBar({super.key, required this.progress});

  final double progress;

  @override
  Widget build(BuildContext context) {
    final double p = progress.clamp(0.0, 1.0);
    return Container(
      height: 8,
      width: double.infinity,
      decoration: BoxDecoration(
        color: NovaPalette.progressTrack,
        borderRadius: BorderRadius.circular(4),
      ),
      child: Align(
        alignment: Alignment.centerLeft,
        child: AnimatedFractionallySizedBox(
          duration: const Duration(milliseconds: 420),
          curve: Curves.easeOutBack,
          widthFactor: p,
          child: Container(
            height: 8,
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(4),
              gradient: const LinearGradient(
                colors: [NovaPalette.progressStart, NovaPalette.progressEnd],
              ),
            ),
          ),
        ),
      ),
    );
  }
}


enum NovaPillVisualState {
  idle,
  listening,
  thinking,
  speaking,
  waitingApproval,
  error,
  approval,
  answer,
  compactDot,
}

extension NovaPillVisualStateX on NovaPillVisualState {
  bool get isCard =>
      this == NovaPillVisualState.approval || this == NovaPillVisualState.answer;
}

/// Reusable Nova Pill capsule/card for Settings preview AND the live draggable overlay.
/// Supports every state from Figma `Nova Pill · Keadaan`: Diam, Mendengarkan,
/// Berpikir, Nova berbicara, Menunggu persetujuan, Error, Kartu jawaban,
/// Kartu persetujuan, dan Mengecil.
class NovaPillCapsuleCard extends StatelessWidget {
  const NovaPillCapsuleCard({
    super.key,
    required this.state,
    required this.sizePreset,
    this.approvalQuestion,
    this.answerText,
    this.answerSeconds,
    this.voiceLevel,
    this.onMicTap,
    this.onStopTap,
    this.onApprove,
    this.onReject,
    this.onExpandFromDot,
  });

  final NovaPillVisualState state;
  final NovaPillSize sizePreset;
  final String? approvalQuestion;
  final String? answerText;
  final int? answerSeconds;

  /// 0..1 microphone RMS while listening; drives volume-reactive waveform bars.
  final ValueListenable<double>? voiceLevel;
  final VoidCallback? onMicTap;
  final VoidCallback? onStopTap;
  final VoidCallback? onApprove;
  final VoidCallback? onReject;
  final VoidCallback? onExpandFromDot;

  @override
  Widget build(BuildContext context) {
    if (state == NovaPillVisualState.compactDot) {
      return Center(
        child: BouncyTap(
          onTap: onExpandFromDot,
          child: SizedBox(
            width: 42,
            height: 42,
            child: Center(
              child: Container(
                width: 13,
                height: 13,
                decoration: const BoxDecoration(
                  shape: BoxShape.circle,
                  color: NovaPalette.accent,
                  boxShadow: [
                    BoxShadow(
                      color: NovaPalette.accentGlowStrong,
                      blurRadius: 16,
                      spreadRadius: 2,
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      );
    }

    final bool approval =
        state == NovaPillVisualState.approval ||
        state == NovaPillVisualState.waitingApproval;
    final bool card = state.isCard;
    final bool micEnabled =
        state == NovaPillVisualState.idle ||
        state == NovaPillVisualState.listening ||
        state == NovaPillVisualState.error ||
        state == NovaPillVisualState.answer;
    final bool micAccent =
        state == NovaPillVisualState.listening ||
        state == NovaPillVisualState.error;
    final bool stopEnabled =
        state == NovaPillVisualState.listening ||
        state == NovaPillVisualState.thinking ||
        state == NovaPillVisualState.speaking ||
        state == NovaPillVisualState.waitingApproval ||
        card;
    final double btnSize = sizePreset == NovaPillSize.kecil
        ? 28
        : (sizePreset == NovaPillSize.besar ? 36 : 32);
    final double radius = card ? 28 : 22;

    Widget roundButton({
      required bool enabled,
      required bool accent,
      required String iconKey,
      VoidCallback? onTap,
    }) {
      return BouncyTap(
        onTap: enabled ? onTap : null,
        haptic: enabled,
        child: Container(
          width: btnSize,
          height: btnSize,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: accent
                ? NovaPalette.accentSolid
                : const Color(0x1FFFFFFF),
            border: Border.all(
              color: accent
                  ? const Color(0x73FFFFFF)
                  : const Color(0x2EFFFFFF),
            ),
            boxShadow: accent
                ? const [
                    BoxShadow(
                      color: NovaPalette.accentGlowStrong,
                      blurRadius: 12,
                      offset: Offset(0, 3),
                    ),
                  ]
                : const [],
          ),
          child: Center(
            child: Opacity(
              opacity: enabled ? 1.0 : 0.32,
              child: NovaSvgIcon(
                iconKey,
                size: sizePreset.iconSize,
                color: Colors.white,
              ),
            ),
          ),
        ),
      );
    }

    Widget cardActionButton({
      required String label,
      required VoidCallback? onTap,
      required bool primary,
    }) {
      return BouncyTap(
        onTap: onTap,
        child: Container(
          height: 38,
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(19),
            color: primary
                ? NovaPalette.accentSolid
                : const Color(0x1FFFFFFF),
            border: Border.all(
              color: primary
                  ? const Color(0x66FFFFFF)
                  : const Color(0x47FFFFFF),
            ),
            boxShadow: primary
                ? const [
                    BoxShadow(
                      color: NovaPalette.accentGlowStrong,
                      blurRadius: 12,
                      offset: Offset(0, 4),
                    ),
                  ]
                : const [],
          ),
          child: Center(
            child: Text(
              label,
              style: const TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w600,
                color: Colors.white,
              ),
            ),
          ),
        ),
      );
    }

    return AnimatedSize(
      duration: const Duration(milliseconds: 300),
      curve: Curves.easeOutCubic,
      alignment: Alignment.topCenter,
      child: Container(
        constraints: card
            ? const BoxConstraints()
            : BoxConstraints(minHeight: sizePreset.height),
        padding: EdgeInsets.fromLTRB(12, card ? 10 : 6, 10, card ? 14 : 6),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(radius),
          gradient: const LinearGradient(
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
            colors: [Color(0xE61A1E2C), Color(0xE60A0C13)],
          ),
          border: Border.all(
            color: state == NovaPillVisualState.error
                ? const Color(0x66FF5C6C)
                : const Color(0x3DFFFFFF),
          ),
          boxShadow: [
            BoxShadow(
              color: approval
                  ? NovaPalette.accentGlowStrong
                  : const Color(0x73000000),
              blurRadius: approval ? 24 : 20,
              offset: Offset(0, approval ? 6 : 8),
            ),
          ],
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisSize: card ? MainAxisSize.max : MainAxisSize.min,
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Padding(
                  padding: const EdgeInsets.only(left: 4),
                  child: _PillWave(state: state, voiceLevel: voiceLevel),
                ),
                SizedBox(width: card ? 12 : 20),
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    roundButton(
                      enabled: micEnabled,
                      accent: micAccent,
                      iconKey: 'mic_pill',
                      onTap: onMicTap,
                    ),
                    const SizedBox(width: 8),
                    roundButton(
                      enabled: stopEnabled,
                      accent: false,
                      iconKey: 'stop',
                      onTap: onStopTap,
                    ),
                  ],
                ),
              ],
            ),
            if (state == NovaPillVisualState.approval) ...[
              const SizedBox(height: 10),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 4),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      approvalQuestion ??
                          'Pindahkan 8 berkas dari Unduhan ke folder Kuliah?',
                      style: const TextStyle(
                        fontSize: 14,
                        height: 1.4,
                        color: Color(0xEBFFFFFF),
                      ),
                    ),
                    const SizedBox(height: 6),
                    const Text(
                      'Kedaluwarsa dalam 1 jam',
                      style: TextStyle(fontSize: 12, color: Color(0x99FFFFFF)),
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        Expanded(
                          child: cardActionButton(
                            label: 'Setujui',
                            primary: true,
                            onTap: onApprove,
                          ),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: cardActionButton(
                            label: 'Tolak',
                            primary: false,
                            onTap: onReject,
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ],
            if (state == NovaPillVisualState.answer) ...[
              const SizedBox(height: 12),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 4),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      (answerText ?? '').trim().isEmpty
                          ? 'Ada 2 hal penting: tenggat Algoritma Jumat 20.00 dan email dari dosen.'
                          : answerText!.trim(),
                      style: const TextStyle(
                        fontSize: 14,
                        height: 1.45,
                        color: Color(0xEBFFFFFF),
                      ),
                    ),
                    const SizedBox(height: 10),
                    const Text(
                      'Ketuk Stop untuk menutup',
                      style: TextStyle(
                        fontSize: 12,
                        color: Color(0x99FFFFFF),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _PillWave extends StatefulWidget {
  const _PillWave({required this.state, this.voiceLevel});

  final NovaPillVisualState state;
  final ValueListenable<double>? voiceLevel;

  @override
  State<_PillWave> createState() => _PillWaveState();
}

class _PillWaveState extends State<_PillWave>
    with SingleTickerProviderStateMixin {
  late final AnimationController _ctrl = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 900),
  );

  bool get _animated =>
      widget.state == NovaPillVisualState.thinking ||
      widget.state == NovaPillVisualState.speaking ||
      widget.state == NovaPillVisualState.answer ||
      (widget.state == NovaPillVisualState.listening &&
          widget.voiceLevel == null);

  @override
  void initState() {
    super.initState();
    _syncAnimation();
  }

  @override
  void didUpdateWidget(covariant _PillWave oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.state != widget.state ||
        oldWidget.voiceLevel != widget.voiceLevel) {
      _syncAnimation();
    }
  }

  void _syncAnimation() {
    if (_animated) {
      if (!_ctrl.isAnimating) _ctrl.repeat();
    } else {
      _ctrl.stop();
      _ctrl.value = 0.0;
    }
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final bool reactive =
        widget.state == NovaPillVisualState.listening &&
        widget.voiceLevel != null;
    final Listenable animation = reactive
        ? Listenable.merge([_ctrl, widget.voiceLevel!])
        : _ctrl;
    return SizedBox(
      width: 39,
      height: 32,
      child: AnimatedBuilder(
        animation: animation,
        builder: (context, _) {
          return CustomPaint(
            painter: _PillWavePainter(
              state: widget.state,
              phase: _ctrl.value,
              level: widget.voiceLevel?.value ?? 0.0,
            ),
          );
        },
      ),
    );
  }
}

class _PillWavePainter extends CustomPainter {
  const _PillWavePainter({
    required this.state,
    required this.phase,
    required this.level,
  });

  final NovaPillVisualState state;
  final double phase;
  final double level;

  static const double _barW = 3.0;
  static const double _gap = 3.0;
  static const int _count = 7;
  static const List<double> _listenPattern = [
    0.62,
    1.0,
    0.82,
    0.58,
    0.92,
    0.72,
    0.5,
  ];

  @override
  void paint(Canvas canvas, Size size) {
    final double totalW = _count * _barW + (_count - 1) * _gap;
    final double startX = (size.width - totalW) / 2.0;
    final double cy = size.height / 2.0;
    final Paint paint = Paint()..style = PaintingStyle.fill;

    void bar(int i, double h, Color color, {double width = _barW}) {
      paint.color = color;
      final double x = startX + i * (_barW + _gap) + (_barW - width) / 2.0;
      final double clamped = h.clamp(2.0, 28.0);
      final double r = math.min(width, clamped) / 2.0;
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          Rect.fromLTWH(x, cy - clamped / 2.0, width, clamped),
          Radius.circular(r),
        ),
        paint,
      );
    }

    switch (state) {
      case NovaPillVisualState.idle:
        for (int i = 0; i < _count; i++) {
          bar(i, 2.0, const Color(0x59FFFFFF));
        }
        return;
      case NovaPillVisualState.listening:
        final double lvl = level > 0.02
            ? level.clamp(0.0, 1.0)
            : 0.26 + 0.16 * math.sin(phase * math.pi * 2).abs();
        for (int i = 0; i < _count; i++) {
          final double h = 4.5 + 21.5 * lvl * _listenPattern[i];
          bar(i, h, Colors.white);
        }
        return;
      case NovaPillVisualState.thinking:
        for (int i = 0; i < _count; i++) {
          final double wave =
              0.5 + 0.5 * math.sin(phase * math.pi * 2 + i * 0.7);
          bar(i, 6.0 + wave * 7.0, const Color(0xB8FFFFFF));
        }
        return;
      case NovaPillVisualState.speaking:
        for (int i = 0; i < _count; i++) {
          final double wave =
              0.5 + 0.5 * math.sin(phase * math.pi * 2 + i * 0.85);
          bar(i, 5.0 + wave * 19.0, const Color(0xFFD5E4FF));
        }
        return;
      case NovaPillVisualState.waitingApproval:
      case NovaPillVisualState.approval:
        for (int i = 0; i < _count; i++) {
          final double x = startX + i * (_barW + _gap) + _barW / 2.0;
          paint.color = i >= 5
              ? NovaPalette.warning
              : NovaPalette.warning.withValues(alpha: 0.55);
          final double r = i == 5 ? 2.4 : 1.6;
          canvas.drawCircle(Offset(x, cy), r, paint);
        }
        return;
      case NovaPillVisualState.error:
        for (int i = 0; i < _count; i++) {
          bar(
            i,
            2.0,
            i < 4 ? NovaPalette.danger : const Color(0x47FFFFFF),
          );
        }
        return;
      case NovaPillVisualState.answer:
        for (int i = 0; i < _count; i++) {
          final double wave =
              0.5 + 0.5 * math.sin(phase * math.pi * 2 + i * 0.62);
          bar(
            i,
            6.0 + wave * 15.0,
            i.isEven ? Colors.white : const Color(0xFFD5E4FF),
          );
        }
        return;
      case NovaPillVisualState.compactDot:
        return;
    }
  }

  @override
  bool shouldRepaint(covariant _PillWavePainter oldDelegate) =>
      oldDelegate.state != state ||
      oldDelegate.phase != phase ||
      oldDelegate.level != level;
}

/// Interactive draggable floating Nova Pill overlay inside the mobile app with
/// 10s auto-shrink, bouncy card transitions, and per-state actions.
class NovaFloatingPillOverlay extends StatefulWidget {
  const NovaFloatingPillOverlay({
    super.key,
    required this.sizePreset,
    required this.autoShrink,
    required this.state,
    this.approvalQuestion,
    this.answerText,
    this.answerSeconds,
    this.voiceLevel,
    required this.onMicTap,
    required this.onStopTap,
    required this.onApprove,
    required this.onReject,
    required this.onAutoShrinkTriggered,
    required this.onExpandFromDot,
  });

  final NovaPillSize sizePreset;
  final bool autoShrink;
  final NovaPillVisualState state;
  final String? approvalQuestion;
  final String? answerText;
  final int? answerSeconds;
  final ValueListenable<double>? voiceLevel;
  final VoidCallback onMicTap;
  final VoidCallback onStopTap;
  final VoidCallback onApprove;
  final VoidCallback onReject;
  final VoidCallback onAutoShrinkTriggered;
  final VoidCallback onExpandFromDot;

  @override
  State<NovaFloatingPillOverlay> createState() =>
      _NovaFloatingPillOverlayState();
}

class _NovaFloatingPillOverlayState extends State<NovaFloatingPillOverlay> {
  double _dx = 0;
  double _dy = 0;
  Timer? _idleTimer;

  @override
  void initState() {
    super.initState();
    _armTimer();
  }

  @override
  void didUpdateWidget(covariant NovaFloatingPillOverlay oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.autoShrink != widget.autoShrink ||
        oldWidget.state != widget.state) {
      _armTimer();
    }
  }

  void _armTimer() {
    _idleTimer?.cancel();
    // Auto-close/shrink timer disabled so Nova Pill never vanishes while processing.
  }

  @override
  void dispose() {
    _idleTimer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final Size screen = MediaQuery.sizeOf(context);
    final EdgeInsets pad = MediaQuery.paddingOf(context);
    final bool compact = widget.state == NovaPillVisualState.compactDot;
    final bool card = widget.state.isCard;
    final double cardWidth = compact
        ? 42.0
        : card
        ? math.min(340.0, screen.width - 36.0)
        : switch (widget.sizePreset) {
            NovaPillSize.kecil => 196.0,
            NovaPillSize.sedang => 210.0,
            NovaPillSize.besar => 224.0,
          };
    final double baseLeft = ((screen.width - cardWidth) / 2 + _dx).clamp(
      14.0,
      math.max(14.0, screen.width - cardWidth - 14.0),
    );
    final double baseTop = (pad.top + 8 + _dy).clamp(
      pad.top + 4,
      screen.height - 220,
    );

    return AnimatedPositioned(
      duration: const Duration(milliseconds: 260),
      curve: Curves.easeOutCubic,
      left: baseLeft,
      top: baseTop,
      width: cardWidth,
      child: GestureDetector(
        onPanUpdate: (d) {
          _idleTimer?.cancel();
          setState(() {
            _dx += d.delta.dx;
            _dy += d.delta.dy;
          });
        },
        onPanEnd: (_) {
          HapticFeedback.lightImpact();
          _armTimer();
        },
        child: NovaPillCapsuleCard(
          state: widget.state,
          sizePreset: widget.sizePreset,
          approvalQuestion: widget.approvalQuestion,
          answerText: widget.answerText,
          answerSeconds: widget.answerSeconds,
          voiceLevel: widget.voiceLevel,
          onMicTap: () {
            _armTimer();
            widget.onMicTap();
          },
          onStopTap: () {
            _armTimer();
            widget.onStopTap();
          },
          onApprove: widget.onApprove,
          onReject: widget.onReject,
          onExpandFromDot: () {
            _armTimer();
            widget.onExpandFromDot();
          },
        ),
      ),
    );
  }
}

/// Frosted pill-shaped Liquid Glass text field used inside dialogs and sheets.
class NovaGlassInputField extends StatelessWidget {
  const NovaGlassInputField({
    super.key,
    required this.palette,
    required this.controller,
    this.hintText = '',
    this.autofocus = false,
    this.maxLength,
    this.onSubmitted,
  });

  final NovaPalette palette;
  final TextEditingController controller;
  final String hintText;
  final bool autofocus;
  final int? maxLength;
  final ValueChanged<String>? onSubmitted;

  @override
  Widget build(BuildContext context) {
    return TextField(
      controller: controller,
      autofocus: autofocus,
      maxLength: maxLength,
      onSubmitted: onSubmitted,
      cursorColor: NovaPalette.accent,
      style: TextStyle(
        fontSize: 15,
        fontWeight: FontWeight.w500,
        color: palette.textPrimary,
      ),
      decoration: InputDecoration(
        hintText: hintText,
        hintStyle: TextStyle(
          fontSize: 14,
          fontWeight: FontWeight.w400,
          color: palette.textDim,
        ),
        counterText: '',
        filled: true,
        fillColor: palette.inputFillBg,
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 16,
          vertical: 14,
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(20),
          borderSide: BorderSide(color: palette.inputBorder, width: 1.0),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(20),
          borderSide: const BorderSide(color: NovaPalette.accent, width: 1.5),
        ),
      ),
    );
  }
}

/// Unified thickly frosted Liquid Glass bottom sheet with soft blurred barrier & drag handle.
Future<T?> showNovaGlassSheet<T>({
  required BuildContext context,
  required NovaPalette palette,
  required WidgetBuilder builder,
  bool isScrollControlled = true,
  double maxHeightFraction = 0.80,
}) {
  return showModalBottomSheet<T>(
    context: context,
    isScrollControlled: isScrollControlled,
    backgroundColor: Colors.transparent,
    barrierColor: Colors.black.withValues(alpha: palette.isDark ? 0.56 : 0.30),
    builder: (ctx) {
      final double bottomInset = MediaQuery.viewInsetsOf(ctx).bottom;
      final double maxH = MediaQuery.sizeOf(ctx).height * maxHeightFraction;
      return Padding(
        padding: EdgeInsets.fromLTRB(16, 16, 16, bottomInset + 20),
        child: SafeArea(
          top: false,
          child: RepaintBoundary(
            child: LiquidGlassSurface(
              palette: palette,
              borderRadius: 30,
              backdropBlur: true,
              blurMultiplier: 0.9,
              customBg: palette.modalBg,
              customBorder: palette.modalBorder,
              customShadow: [
                BoxShadow(
                  color: Colors.black.withValues(
                    alpha: palette.isDark ? 0.50 : 0.16,
                  ),
                  blurRadius: 20,
                  offset: const Offset(0, 8),
                ),
              ],
              padding: const EdgeInsets.fromLTRB(20, 10, 20, 20),
              child: ConstrainedBox(
                constraints: BoxConstraints(maxHeight: maxH),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Container(
                      width: 40,
                      height: 4,
                      margin: const EdgeInsets.only(bottom: 14),
                      decoration: BoxDecoration(
                        color: palette.textPrimary.withValues(alpha: 0.28),
                        borderRadius: BorderRadius.circular(2),
                      ),
                    ),
                    Flexible(
                      child: SingleChildScrollView(
                        physics: const BouncingScrollPhysics(),
                        child: builder(ctx),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      );
    },
  );
}

/// Unified Liquid Glass centered text-input modal dialog with bouncy spring entrance.
Future<String?> showNovaTextInputDialog({
  required BuildContext context,
  required NovaPalette palette,
  required String title,
  String subtitle = '',
  String initialValue = '',
  String hintText = '',
  String iconKey = 'music',
  String confirmLabel = 'Simpan',
  String cancelLabel = 'Batal',
}) {
  return showGeneralDialog<String>(
    context: context,
    barrierDismissible: true,
    barrierLabel: MaterialLocalizations.of(context).modalBarrierDismissLabel,
    barrierColor: Colors.black.withValues(alpha: palette.isDark ? 0.58 : 0.30),
    transitionDuration: const Duration(milliseconds: 300),
    transitionBuilder: (ctx, anim, _, child) {
      final double curved = Curves.easeOutBack.transform(anim.value);
      return FadeTransition(
        opacity: anim,
        child: Transform.scale(
          scale: 0.90 + 0.10 * curved,
          child: child,
        ),
      );
    },
    pageBuilder: (ctx, _, _) {
      final double bottomInset = MediaQuery.viewInsetsOf(ctx).bottom;
      return Material(
        type: MaterialType.transparency,
        child: Center(
          child: SingleChildScrollView(
            padding: EdgeInsets.fromLTRB(24, 24, 24, bottomInset + 24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 380),
              child: RepaintBoundary(
                child: _NovaTextInputDialogCard(
                  palette: palette,
                  title: title,
                  subtitle: subtitle,
                  initialValue: initialValue,
                  hintText: hintText,
                  iconKey: iconKey,
                  confirmLabel: confirmLabel,
                  cancelLabel: cancelLabel,
                ),
              ),
            ),
          ),
        ),
      );
    },
  );
}

class _NovaTextInputDialogCard extends StatefulWidget {
  const _NovaTextInputDialogCard({
    required this.palette,
    required this.title,
    required this.subtitle,
    required this.initialValue,
    required this.hintText,
    required this.iconKey,
    required this.confirmLabel,
    required this.cancelLabel,
  });

  final NovaPalette palette;
  final String title;
  final String subtitle;
  final String initialValue;
  final String hintText;
  final String iconKey;
  final String confirmLabel;
  final String cancelLabel;

  @override
  State<_NovaTextInputDialogCard> createState() =>
      _NovaTextInputDialogCardState();
}

class _NovaTextInputDialogCardState extends State<_NovaTextInputDialogCard> {
  late final TextEditingController _textCtrl;

  @override
  void initState() {
    super.initState();
    _textCtrl = TextEditingController(text: widget.initialValue);
  }

  @override
  void dispose() {
    _textCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final NovaPalette palette = widget.palette;
    return LiquidGlassSurface(
      palette: palette,
      borderRadius: 28,
      backdropBlur: true,
      blurMultiplier: 2.0,
      customBg: palette.modalBg,
      customBorder: palette.modalBorder,
      customShadow: [
        BoxShadow(
          color: Colors.black.withValues(alpha: palette.isDark ? 0.60 : 0.18),
          blurRadius: 40,
          offset: const Offset(0, 16),
        ),
      ],
      padding: const EdgeInsets.all(22),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              NovaIconCircle(
                palette: palette,
                iconKey: widget.iconKey,
                size: 40,
                iconSize: 18,
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      widget.title,
                      style: TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.w600,
                        letterSpacing: -0.35,
                        color: palette.textPrimary,
                      ),
                    ),
                    if (widget.subtitle.isNotEmpty) ...[
                      const SizedBox(height: 2),
                      Text(
                        widget.subtitle,
                        style: TextStyle(
                          fontSize: 12,
                          color: palette.textSecondary,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          NovaDivider(palette: palette),
          const SizedBox(height: 16),
          NovaGlassInputField(
            palette: palette,
            controller: _textCtrl,
            autofocus: true,
            hintText: widget.hintText,
            onSubmitted: (v) => Navigator.pop(context, v.trim()),
          ),
          const SizedBox(height: 18),
          Row(
            children: [
              Expanded(
                child: NovaSecondaryPillButton(
                  palette: palette,
                  label: widget.cancelLabel,
                  height: 44,
                  onTap: () => Navigator.pop(context),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: NovaPrimaryPillButton(
                  label: widget.confirmLabel,
                  height: 44,
                  onTap: () => Navigator.pop(context, _textCtrl.text.trim()),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
