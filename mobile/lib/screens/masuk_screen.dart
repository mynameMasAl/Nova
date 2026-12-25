import 'package:flutter/material.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import '../theme/nova_icons.dart';
import '../theme/nova_theme.dart';
import '../widgets/liquid_glass.dart';

/// `01 · Masuk` screen matching Figma node `2:2` with Liquid Glass orb and Google CTA.
class MasukScreen extends StatefulWidget {
  const MasukScreen({
    super.key,
    required this.palette,
    this.onSignedInOverride,
    this.onGoogleStarted,
  });

  final NovaPalette palette;
  final VoidCallback? onSignedInOverride;
  final VoidCallback? onGoogleStarted;

  @override
  State<MasukScreen> createState() => _MasukScreenState();
}

class _MasukScreenState extends State<MasukScreen> {
  bool _busy = false;
  String? _error;

  Future<void> _signInGoogle() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      if (widget.onSignedInOverride != null) {
        widget.onSignedInOverride!();
        return;
      }
      widget.onGoogleStarted?.call();
      await Supabase.instance.client.auth.signInWithOAuth(
        OAuthProvider.google,
        redirectTo: 'id.nova.mobile://login-callback',
        queryParams: {'prompt':'select_account'},
      );
    } catch (_) {
      if (mounted) {
        setState(
          () => _error =
              'Login Google belum berhasil. Periksa koneksi internet Anda.',
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final NovaPalette p = widget.palette;
    return Scaffold(
      backgroundColor: p.background,
      body: NovaAmbientBackdrop(
        palette: p,
        child: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(24, 8, 24, 8),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // Top Bar (`NOVA`)
                SizedBox(
                  height: 48,
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: Text(
                      'NOVA',
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        letterSpacing: 2.0,
                        color: p.textPrimary,
                      ),
                    ),
                  ),
                ),
                const Spacer(flex: 2),
                // Identitas Nova (216x216 Liquid Glass Orb)
                Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      NovaBouncyOrb(
                        palette: p,
                        size: 216,
                        labelText: 'nova',
                      ),
                      const SizedBox(height: 12),
                      Text(
                        'Asisten Pribadi',
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w500,
                          color: p.textPrimary,
                        ),
                      ),
                    ],
                  ),
                ),
                const Spacer(flex: 2),
                // Selamat datang heading
                Text(
                  'Hari lebih\ntertata.',
                  style: TextStyle(
                    fontSize: 48,
                    height: 1.06,
                    fontWeight: FontWeight.w600,
                    letterSpacing: -2.0,
                    color: p.textPrimary,
                  ),
                ),
                const SizedBox(height: 10),
                Text(
                  'Pantau tugas, atur rutinitas, dan kendalikan desktop dari ponsel.',
                  style: TextStyle(
                    fontSize: 14,
                    height: 1.5,
                    color: p.textSecondary,
                  ),
                ),
                const Spacer(flex: 2),
                if (_error != null) ...[
                  Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: Text(
                      _error!,
                      style: const TextStyle(
                        fontSize: 12,
                        color: NovaPalette.warning,
                      ),
                    ),
                  ),
                ],
                // White Google Pill Button (`Lanjutkan dengan Google`)
                BouncyTap(
                  onTap: _busy ? null : _signInGoogle,
                  child: Container(
                    height: 48,
                    width: double.infinity,
                    decoration: BoxDecoration(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(24),
                      boxShadow: [
                        BoxShadow(
                          color: Colors.black.withValues(alpha: 0.16),
                          blurRadius: 16,
                          offset: const Offset(0, 6),
                        ),
                      ],
                    ),
                    child: Center(
                      child: _busy
                          ? const SizedBox(
                              width: 20,
                              height: 20,
                              child: CircularProgressIndicator(
                                strokeWidth: 2.2,
                                color: Color(0xFF172335),
                              ),
                            )
                          : const Padding(
                              padding: EdgeInsets.symmetric(horizontal: 14),
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  NovaSvgIcon(
                                    'google',
                                    size: 20,
                                    preserveColors: true,
                                  ),
                                  SizedBox(width: 9),
                                  Flexible(
                                    child: Text(
                                      'Lanjutkan dengan Google',
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                      style: TextStyle(
                                        fontSize: 14,
                                        fontWeight: FontWeight.w600,
                                        color: Color(0xFF172335),
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                            ),
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                Center(
                  child: Text(
                    'Pilih akun Google yang sama dengan Nova Desktop agar HP dapat mengirim perintah ke laptop.',
                    style: TextStyle(
                      fontSize: 12,
                      color: p.textSecondary,
                    ),
                  ),
                ),
                const SizedBox(height: 8),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
