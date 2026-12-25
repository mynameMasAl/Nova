import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

/// Semantic mapping to downloaded Figma SVG assets under `assets/icons/`.
class NovaIcons {
  NovaIcons._();

  static const Map<String, String> _files = {
    'google': 'assets/icons/0bd9a048b3b354dc.svg',
    'home_active': 'assets/icons/55f4147395de8499.svg',
    'home': 'assets/icons/59a62cc50c4fe578.svg',
    'tasks_active': 'assets/icons/fb123052b49a9747.svg',
    'tasks': 'assets/icons/98f70cc9133505ae.svg',
    'modes_active': 'assets/icons/05c5ed6a9ca2b5de.svg',
    'modes': 'assets/icons/9c5b38c97982abab.svg',
    'settings_active': 'assets/icons/e894a7f94757a8f9.svg',
    'settings': 'assets/icons/9035b79feafefe29.svg',
    'tasks_hdr': 'assets/icons/02d2307185df0c87.svg',
    'modes_hdr': 'assets/icons/0d43535a0447acd3.svg',
    'settings_hdr': 'assets/icons/da4291c0a75fa96f.svg',
    'mic_btn': 'assets/icons/3bdce1af56bba975.svg',
    'mic_orb': 'assets/icons/21f7584c3ae32d02.svg',
    'mic_small': 'assets/icons/7da07766253abe39.svg',
    'mic_pill': 'assets/icons/fa0502868a38fe75.svg',
    'stop': 'assets/icons/25e3cdd3285ed408.svg',
    'stop_voice': 'assets/icons/0f22fea394844e9d.svg',
    'keyboard': 'assets/icons/611077918d7ebaa4.svg',
    'close': 'assets/icons/4b3a76991f2fe344.svg',
    'back': 'assets/icons/7cfb866496c8f378.svg',
    'chev': 'assets/icons/bb74649fbf6487c9.svg',
    'moon': 'assets/icons/58adc6a2623e7d85.svg',
    'sun': 'assets/icons/76baa8655f6c1c80.svg',
    'calendar': 'assets/icons/8d9974c4e5e398af.svg',
    'calendar_lg': 'assets/icons/e7281aeba7744e50.svg',
    'mail': 'assets/icons/2f6018f2fb6f2878.svg',
    'globe': 'assets/icons/d07565a7a6ae644d.svg',
    'folder': 'assets/icons/cd90f2ada403710e.svg',
    'research': 'assets/icons/4e29cb20b79775d4.svg',
    'check': 'assets/icons/a4f07917853ee809.svg',
    'check_lg': 'assets/icons/a0be216f21a14c52.svg',
    'plus': 'assets/icons/d933525e6827e409.svg',
    'bell': 'assets/icons/3185e5ed34bb0527.svg',
    'music': 'assets/icons/d0c123331e6bc140.svg',
    'shield': 'assets/icons/fee25253f7c739bd.svg',
    'monitor': 'assets/icons/1fd73131d4d14bf4.svg',
    'chat': 'assets/icons/051fec7441a179f8.svg',
    'eye': 'assets/icons/6e8676490b33a91d.svg',
    'move': 'assets/icons/97bfef0b471a4f17.svg',
    'clock': 'assets/icons/76eb2b33ecd1487f.svg',
  };

  static String pathFor(String key) => _files[key] ?? _files['monitor']!;
}

/// Crisp SVG icon widget preserving natural proportions and tinting cleanly for Dark/Light themes.
class NovaSvgIcon extends StatelessWidget {
  const NovaSvgIcon(
    this.iconKey, {
    super.key,
    this.size = 18,
    this.color,
    this.preserveColors = false,
  });

  final String iconKey;
  final double size;
  final Color? color;
  final bool preserveColors;

  @override
  Widget build(BuildContext context) {
    final bool keepOriginal = preserveColors || iconKey == 'google';
    final Color effectiveColor =
        color ?? IconTheme.of(context).color ?? Colors.white;
    return SizedBox(
      width: size,
      height: size,
      child: SvgPicture.asset(
        NovaIcons.pathFor(iconKey),
        fit: BoxFit.contain,
        colorFilter: keepOriginal
            ? null
            : ColorFilter.mode(effectiveColor, BlendMode.srcIn),
      ),
    );
  }
}
