import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import 'screens/main_shell.dart';
import 'screens/masuk_screen.dart';
import 'state/nova_controller.dart';
import 'theme/nova_theme.dart';
import 'widgets/liquid_glass.dart';

export 'state/nova_controller.dart' show agendaSpeech;

const String _envUrl = String.fromEnvironment('SUPABASE_URL');
const String _envKey = String.fromEnvironment('SUPABASE_PUBLISHABLE_KEY');

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);

  final SharedPreferences prefs = await SharedPreferences.getInstance();
  final String endpoint =
      _envUrl.isEmpty ? (prefs.getString('novaUrl') ?? '') : _envUrl;
  final String key =
      _envKey.isEmpty ? (prefs.getString('novaKey') ?? '') : _envKey;
  final bool configured = endpoint.isNotEmpty && key.isNotEmpty;

  if (configured) {
    await Supabase.initialize(url: endpoint, publishableKey: key);
  }

  final NovaController controller = NovaController(
    supabaseConfigured: configured,
  );
  await controller.initPreferences();

  runApp(NovaApp(controller: controller));
}

class NovaApp extends StatefulWidget {
  const NovaApp({super.key, required this.controller});

  final NovaController controller;

  @override
  State<NovaApp> createState() => _NovaAppState();
}

class _NovaAppState extends State<NovaApp> {
  late bool _isDark;
  late NovaGlassEffect _glassEffect;
  late bool _configured;

  @override
  void initState() {
    super.initState();
    _syncSnapshot();
    widget.controller.addListener(_onControllerChanged);
  }

  @override
  void didUpdateWidget(covariant NovaApp oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.controller != widget.controller) {
      oldWidget.controller.removeListener(_onControllerChanged);
      _syncSnapshot();
      widget.controller.addListener(_onControllerChanged);
    }
  }

  @override
  void dispose() {
    widget.controller.removeListener(_onControllerChanged);
    super.dispose();
  }

  void _syncSnapshot() {
    _isDark = widget.controller.palette.isDark;
    _glassEffect = widget.controller.palette.glassEffect;
    _configured = widget.controller.supabaseConfigured;
  }

  void _onControllerChanged() {
    final bool nextDark = widget.controller.palette.isDark;
    final NovaGlassEffect nextGlass = widget.controller.palette.glassEffect;
    final bool nextCfg = widget.controller.supabaseConfigured;
    // Only rebuild MaterialApp + ThemeData when theme or auth config actually changes.
    // Avoids dropping 120 Hz frames during background sync/polling ticks.
    if (nextDark != _isDark || nextGlass != _glassEffect || nextCfg != _configured) {
      setState(_syncSnapshot);
    }
  }

  @override
  Widget build(BuildContext context) {
    final NovaPalette p = widget.controller.palette;
    SystemChrome.setSystemUIOverlayStyle(
      SystemUiOverlayStyle(
        statusBarColor: Colors.transparent,
        systemNavigationBarColor: Colors.transparent,
        statusBarIconBrightness: p.isDark ? Brightness.light : Brightness.dark,
        systemNavigationBarIconBrightness:
            p.isDark ? Brightness.light : Brightness.dark,
      ),
    );

    return MaterialApp(
      title: 'Nova',
      debugShowCheckedModeBanner: false,
      theme: p.toMaterialTheme(),
      home: widget.controller.supabaseConfigured
          ? AccountGate(controller: widget.controller)
          : ProjectSetupScreen(controller: widget.controller),
    );
  }
}

/// Liquid Glass Supabase setup fallback when compiled without --dart-define keys.
class ProjectSetupScreen extends StatefulWidget {
  const ProjectSetupScreen({super.key, required this.controller});

  final NovaController controller;

  @override
  State<ProjectSetupScreen> createState() => _ProjectSetupScreenState();
}

class _ProjectSetupScreenState extends State<ProjectSetupScreen> {
  final TextEditingController _endpoint = TextEditingController();
  final TextEditingController _key = TextEditingController();
  bool _busy = false;
  String? _message;

  @override
  void dispose() {
    _endpoint.dispose();
    _key.dispose();
    super.dispose();
  }

  Future<void> _connect() async {
    final Uri? uri = Uri.tryParse(_endpoint.text.trim());
    final String publicKey = _key.text.trim();
    if (uri == null ||
        uri.scheme != 'https' ||
        uri.host.isEmpty ||
        !publicKey.startsWith('sb_publishable_')) {
      setState(
        () => _message =
            'Isi URL HTTPS proyek dan publishable key yang diawali sb_publishable_.',
      );
      return;
    }
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await Supabase.initialize(url: uri.origin, publishableKey: publicKey);
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('novaUrl', uri.origin);
      await prefs.setString('novaKey', publicKey);
      if (mounted) {
        final NovaController nextCtrl = NovaController(
          supabaseConfigured: true,
        );
        await nextCtrl.initPreferences();
        if (!mounted) return;
        Navigator.of(context).pushReplacement(
          MaterialPageRoute<void>(
            builder: (_) => AccountGate(controller: nextCtrl),
          ),
        );
      }
    } catch (_) {
      if (mounted) setState(() => _message = 'Proyek belum dapat dihubungkan.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final NovaPalette p = widget.controller.palette;
    return Scaffold(
      backgroundColor: p.background,
      body: NovaAmbientBackdrop(
        palette: p,
        child: SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'NOVA',
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    letterSpacing: 2.0,
                    color: p.textPrimary,
                  ),
                ),
                const SizedBox(height: 24),
                Text(
                  'Hubungkan Proyek',
                  style: TextStyle(
                    fontSize: 34,
                    fontWeight: FontWeight.w600,
                    letterSpacing: -1.2,
                    color: p.textPrimary,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  'Masukkan URL Supabase dan Publishable Key untuk menyinkronkan Nova.',
                  style: TextStyle(fontSize: 14, color: p.textSecondary),
                ),
                const SizedBox(height: 20),
                LiquidGlassSurface(
                  palette: p,
                  borderRadius: 24,
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    children: [
                      TextField(
                        controller: _endpoint,
                        style: TextStyle(color: p.textPrimary),
                        decoration: InputDecoration(
                          labelText: 'URL proyek Supabase',
                          labelStyle: TextStyle(color: p.textMuted),
                        ),
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: _key,
                        style: TextStyle(color: p.textPrimary),
                        decoration: InputDecoration(
                          labelText: 'Publishable key',
                          labelStyle: TextStyle(color: p.textMuted),
                        ),
                      ),
                    ],
                  ),
                ),
                if (_message != null) ...[
                  const SizedBox(height: 12),
                  Text(
                    _message!,
                    style: const TextStyle(color: NovaPalette.warning),
                  ),
                ],
                const Spacer(),
                NovaPrimaryPillButton(
                  label: 'Lanjutkan',
                  busy: _busy,
                  onTap: _connect,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Switches smoothly between Figma `01 · Masuk` and `MainShell` based on Supabase Auth session.
class AccountGate extends StatefulWidget {
  const AccountGate({super.key, required this.controller});

  final NovaController controller;
  @override
  State<AccountGate> createState() => _AccountGateState();
}

class _AccountGateState extends State<AccountGate> {
  String? confirmed;
  bool choosing = false;
  NovaController get controller => widget.controller;

  @override
  void initState() {
    super.initState();
    SharedPreferences.getInstance().then((prefs) {
      if (mounted) setState(() => confirmed = prefs.getString('confirmedGoogleAccount'));
    });
  }

  @override
  Widget build(BuildContext context) {
    final SupabaseClient db = Supabase.instance.client;
    return StreamBuilder<AuthState>(
      stream: db.auth.onAuthStateChange,
      builder: (context, snapshot) {
        final user = db.auth.currentUser;
        final google = user?.appMetadata['provider'] == 'google' ||
            (user?.identities?.any((i) => i.provider == 'google') ?? false);
        if (choosing && google && snapshot.data?.event == AuthChangeEvent.signedIn && user != null) {
          choosing = false;
          confirmed = user.id;
          SharedPreferences.getInstance().then((prefs) => prefs.setString('confirmedGoogleAccount', user.id));
        }
        final bool signedIn = google && user != null && confirmed == user.id && db.auth.currentSession != null;
        return AnimatedSwitcher(
          duration: const Duration(milliseconds: 360),
          switchInCurve: Curves.easeOutCubic,
          switchOutCurve: Curves.easeInCubic,
          child: signedIn
              ? MainShell(
                  key: ValueKey<String>(db.auth.currentUser?.id ?? 'main'),
                  controller: controller,
                )
              : MasukScreen(
                  key: const ValueKey<String>('masuk'),
                  palette: controller.palette,
                  onGoogleStarted: () => choosing = true,
                ),
        );
      },
    );
  }
}
