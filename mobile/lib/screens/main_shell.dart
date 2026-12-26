import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import '../services/tts_service.dart';
import '../state/nova_controller.dart';
import '../theme/nova_icons.dart';
import '../theme/nova_theme.dart';
import '../widgets/liquid_glass.dart';
import 'edit_mode_screen.dart';
import 'proposal_review_screen.dart';
import 'voice_assistant_screen.dart';

/// Main 4-tab shell (`Beranda`, `Tugas`, `Mode`, `Pengaturan`) matching Figma 02/04/06/08/09
/// with swipeable PageView, bouncy floating Liquid Glass nav pill, and interactive Nova Pill overlay.
class MainShell extends StatefulWidget {
  const MainShell({
    super.key,
    required this.controller,
  });

  final NovaController controller;

  @override
  State<MainShell> createState() => _MainShellState();
}

class _MainShellState extends State<MainShell> with WidgetsBindingObserver {
  late final PageController _pageCtrl = PageController(initialPage: 0);
  final ValueNotifier<double> _pageOffset = ValueNotifier<double>(0.0);
  int _tabIndex = 0;
  bool _permissionSheetShown = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _pageCtrl.addListener(_onPageScroll);
    widget.controller.onSystemOpenVoice = () {
      if (mounted) _openVoiceAssistant();
    };
    widget.controller.startPolling();
    WidgetsBinding.instance.addPostFrameCallback((_) => _checkFirstRunPermissions());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      widget.controller.refreshSystemPermissions();
    }
  }

  Future<void> _checkFirstRunPermissions() async {
    await widget.controller.refreshSystemPermissions();
    if (!mounted || _permissionSheetShown) return;
    final ctrl = widget.controller;
    // Skip prompting inside headless widget tests where platform channels return false/no-op.
    if (ctrl.hasCoreMobilePermissions) return;
    final prefs = await SharedPreferences.getInstance();
    if (prefs.getBool('novaPermPromptDismissed') == true) return;
    if (!mounted) return;
    _permissionSheetShown = true;
    await _showPermissionsSheet(firstRun: true);
  }

  Future<void> _showPermissionsSheet({bool firstRun = false}) async {
    final p = widget.controller.palette;
    await showNovaGlassSheet<void>(
      context: context,
      palette: p,
      builder: (ctx) => AnimatedBuilder(
        animation: widget.controller,
        builder: (_, _) {
          final ctrl = widget.controller;
          Widget permRow({
            required String iconKey,
            required String title,
            required String subtitle,
            required bool granted,
            required VoidCallback onGrant,
          }) {
            return Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Row(
                children: [
                  NovaIconCircle(palette: p, iconKey: iconKey),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          title,
                          style: TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w600,
                            color: p.textPrimary,
                          ),
                        ),
                        Text(
                          subtitle,
                          style: TextStyle(
                            fontSize: 12,
                            color: p.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  if (granted)
                    Text(
                      'Aktif',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: NovaPalette.success,
                      ),
                    )
                  else
                    SizedBox(
                      width: 96,
                      child: NovaSecondaryPillButton(
                        palette: p,
                        label: 'Izinkan',
                        height: 36,
                        onTap: onGrant,
                      ),
                    ),
                ],
              ),
            );
          }

          return SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Izin & Nova Pill Sistem',
                  style: TextStyle(
                    fontSize: 18,
                    fontWeight: FontWeight.w600,
                    color: p.textPrimary,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  'Aktifkan izin berikut agar Nova Pill bisa melayang di atas aplikasi lain dan menyimpan berkas dengan lancar.',
                  style: TextStyle(fontSize: 13, color: p.textSecondary),
                ),
                const SizedBox(height: 12),
                permRow(
                  iconKey: 'eye',
                  title: 'Tampil di atas aplikasi lain',
                  subtitle:
                      'Jika muncul "App was denied access": 1) ketuk Izinkan & coba aktifkan sekali, '
                      '2) ketuk Buka Info Aplikasi lalu menu ⋮ → Allow restricted settings / Izinkan setelan terbatas, '
                      '3) kembali & aktifkan lagi.',
                  granted: ctrl.overlayGranted,
                  onGrant: ctrl.requestOverlayPermission,
                ),
                if (!ctrl.overlayGranted)
                  Padding(
                    padding: const EdgeInsets.only(left: 48, bottom: 8),
                    child: Align(
                      alignment: Alignment.centerLeft,
                      child: TextButton.icon(
                        onPressed: ctrl.openAppInfoSettings,
                        style: TextButton.styleFrom(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 10,
                            vertical: 4,
                          ),
                          minimumSize: Size.zero,
                          tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                          foregroundColor: NovaPalette.accent,
                        ),
                        icon: const Icon(Icons.settings_outlined, size: 15),
                        label: const Text(
                          'Buka Info Aplikasi (menu ⋮)',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ),
                  ),
                NovaDivider(palette: p),
                permRow(
                  iconKey: 'shield',
                  title: 'Akses penyimpanan',
                  subtitle: 'Baca & simpan file, unduhan, dan cache audio',
                  granted: ctrl.storageGranted,
                  onGrant: ctrl.requestStoragePermission,
                ),
                NovaDivider(palette: p),
                permRow(
                  iconKey: 'mic_small',
                  title: 'Mikrofon & notifikasi',
                  subtitle: 'Perintah suara dan indikator Nova Pill aktif',
                  granted: ctrl.micGranted,
                  onGrant: ctrl.requestMicPermission,
                ),
                const SizedBox(height: 16),
                NovaPrimaryPillButton(
                  label: firstRun ? 'Selesai' : 'Tutup',
                  onTap: () async {
                    if (firstRun) {
                      final prefs = await SharedPreferences.getInstance();
                      await prefs.setBool('novaPermPromptDismissed', true);
                    }
                    if (ctx.mounted) Navigator.pop(ctx);
                  },
                ),
              ],
            ),
          );
        },
      ),
    );
  }

  void _onPageScroll() {
    if (!mounted || !_pageCtrl.hasClients) return;
    final double page = (_pageCtrl.page ?? _tabIndex.toDouble()).clamp(
      0.0,
      3.0,
    );
    // Drive the nav indicator through a notifier instead of setState: swiping
    // between tabs must not rebuild the whole shell + PageView every frame.
    _pageOffset.value = page;
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    widget.controller.onSystemOpenVoice = null;
    widget.controller.stopPolling();
    _pageCtrl.removeListener(_onPageScroll);
    _pageCtrl.dispose();
    _pageOffset.dispose();
    super.dispose();
  }

  void _selectTab(int idx) {
    setState(() => _tabIndex = idx);
    _pageCtrl.animateToPage(
      idx,
      duration: const Duration(milliseconds: 260),
      curve: Curves.easeOutCubic,
    );
  }

  void _openVoiceAssistant() {
    Navigator.of(context).push(
      PageRouteBuilder<void>(
        transitionDuration: const Duration(milliseconds: 380),
        reverseTransitionDuration: const Duration(milliseconds: 300),
        pageBuilder: (_, anim, _) => FadeTransition(
          opacity: anim,
          child: VoiceAssistantScreen(controller: widget.controller),
        ),
      ),
    );
  }

  void _openProposal(NovaAttentionItem item) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => ProposalReviewScreen(
          controller: widget.controller,
          item: item,
        ),
      ),
    );
  }

  void _openEditMode([NovaModeItem? mode]) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => EditModeScreen(
          controller: widget.controller,
          mode: mode,
        ),
      ),
    );
  }

  Future<void> _showNewCommandSheet() async {
    final NovaController ctrl = widget.controller;
    final NovaPalette p = ctrl.palette;
    final TextEditingController taskCtrl = TextEditingController();
    DateTime? deadline;
    bool sending = false;
    String mode = 'run'; // 'run' (mobile_live_v1) | 'agenda' (nova_commands)

    await showNovaGlassSheet<void>(
      context: context,
      palette: p,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) {
          final bool isRun = mode == 'run';
          return Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  NovaIconCircle(
                    palette: p,
                    iconKey: isRun ? 'monitor' : 'plus',
                    size: 40,
                    iconSize: 18,
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          isRun
                              ? 'Kontrol Windows PC'
                              : 'Catat tugas untuk laptop',
                          style: TextStyle(
                            fontSize: 19,
                            fontWeight: FontWeight.w600,
                            letterSpacing: -0.4,
                            color: p.textPrimary,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          isRun
                              ? 'Lintas jaringan lewat Supabase Cloud (tidak perlu Wi-Fi sama).'
                              : 'Disimpan ke antrean agenda desktop Nova.',
                          style: TextStyle(
                            fontSize: 12,
                            color: p.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 14),
              NovaDivider(palette: p),
              const SizedBox(height: 12),
              LiquidSegmentedSlider<String>(
                palette: p,
                options: const ['run', 'agenda'],
                selected: mode,
                labelBuilder: (m) =>
                    m == 'run' ? 'Jalankan di PC' : 'Catat agenda',
                onChanged: (m) => setSheetState(() => mode = m),
              ),
              const SizedBox(height: 12),
              NovaGlassInputField(
                palette: p,
                controller: taskCtrl,
                maxLength: isRun ? 600 : 2000,
                hintText: isRun
                    ? 'Contoh: Buka Notepad / Cek status laptop'
                    : 'Contoh: Kumpulkan laporan Praktikum AI',
              ),
              const SizedBox(height: 12),
              if (!isRun) ...[
                  BouncyTap(
                    onTap: () async {
                      final now = DateTime.now();
                      final d = await showDatePicker(
                        context: ctx,
                        initialDate: now,
                        firstDate: DateTime(now.year, now.month, now.day),
                        lastDate: DateTime(now.year + 5),
                      );
                      if (d == null || !ctx.mounted) return;
                      final t = await showTimePicker(
                        context: ctx,
                        initialTime: TimeOfDay.now(),
                      );
                      if (t == null) return;
                      setSheetState(
                        () => deadline = DateTime(
                          d.year,
                          d.month,
                          d.day,
                          t.hour,
                          t.minute,
                        ),
                      );
                    },
                    child: LiquidGlassSurface(
                      palette: p,
                      borderRadius: 18,
                      subtle: true,
                      customShadow: const [],
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 12,
                      ),
                      child: Row(
                        children: [
                          NovaSvgIcon('clock', size: 17, color: p.textPrimary),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Text(
                              deadline == null
                                  ? 'Batas waktu perintah (opsional)'
                                  : 'Batas waktu: ${deadline!.day}/${deadline!.month} ${TimeOfDay.fromDateTime(deadline!).format(ctx)}',
                              style: TextStyle(
                                fontSize: 13,
                                color: p.textSecondary,
                              ),
                            ),
                          ),
                          if (deadline != null)
                            GestureDetector(
                              onTap: () => setSheetState(() => deadline = null),
                              child: NovaSvgIcon(
                                'close',
                                size: 15,
                                color: p.textMuted,
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 16),
              ],
              if (isRun) const SizedBox(height: 4),
                  NovaPrimaryPillButton(
                    label: isRun ? 'Jalankan di Windows PC' : 'Kirim perintah',
                    iconKey: isRun ? 'monitor' : 'plus',
                    busy: sending,
                    onTap: () async {
                      final clean = taskCtrl.text.trim();
                      if (clean.isEmpty || sending) return;
                      final messenger = ScaffoldMessenger.of(context);
                      setSheetState(() => sending = true);
                      final ok = isRun
                          ? await ctrl.runRemoteDesktopCommand(clean)
                          : await ctrl.queueDesktopCommand(
                              clean,
                              executeBy: deadline,
                            );
                      if (!ctx.mounted) return;
                      Navigator.pop(ctx);
                      messenger.showSnackBar(
                        SnackBar(
                          content: Text(
                            ok
                                ? (isRun
                                    ? (ctrl.desktopOnline
                                        ? 'Perintah dikirim ke Windows PC lewat cloud. Cek hasilnya di tab Tugas.'
                                        : 'PC sedang offline. Perintah mengantre di cloud sampai PC menyala.')
                                    : 'Perintah mencatat tugas tersimpan ke antrean desktop.')
                                : 'Gagal mengirim perintah. Periksa koneksi internet / Supabase.',
                          ),
                        ),
                      );
                    },
                  ),
            ],
          );
        },
      ),
    );
  }

  Future<void> _showInfoSheet(String title, String body,
      {Widget? extraAction}) async {
    final p = widget.controller.palette;
    await showNovaGlassSheet<void>(
      context: context,
      palette: p,
      builder: (ctx) => Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: TextStyle(
              fontSize: 19,
              fontWeight: FontWeight.w600,
              color: p.textPrimary,
            ),
          ),
          const SizedBox(height: 10),
          NovaDivider(palette: p),
          const SizedBox(height: 12),
          Text(
            body,
            style: TextStyle(
              fontSize: 14,
              height: 1.5,
              color: p.textSecondary,
            ),
          ),
          if (extraAction != null) ...[
            const SizedBox(height: 16),
            extraAction,
          ],
          const SizedBox(height: 10),
          NovaSecondaryPillButton(
            palette: p,
            label: 'Tutup',
            onTap: () => Navigator.pop(ctx),
          ),
        ],
      ),
    );
  }

  Future<void> _openBriefingSheet() async {
    final NovaController ctrl = widget.controller;
    await showNovaGlassSheet<void>(
      context: context,
      palette: ctrl.palette,
      maxHeightFraction: 0.78,
      builder: (ctx) => AnimatedBuilder(
        animation: ctrl,
        builder: (ctx, _) {
          final NovaPalette p = ctrl.palette;
          return Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  NovaIconCircle(
                    palette: p,
                    iconKey: 'globe',
                    size: 40,
                    iconSize: 18,
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Briefing Harian · ${ctrl.briefing.timeLabel}',
                          style: TextStyle(
                            fontSize: 19,
                            fontWeight: FontWeight.w600,
                            letterSpacing: -0.3,
                            color: p.textPrimary,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          ctrl.briefingLoading
                              ? 'Mengambil berita terkini dari internet & menyusun ringkasan...'
                              : ctrl.briefingStale
                              ? 'Briefing diperbarui otomatis saat ada berita baru.'
                              : 'Diperbarui ${ctrl.briefing.timeLabel} · ${ctrl.briefing.subtitle}',
                          style: TextStyle(
                            fontSize: 12,
                            color: p.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              NovaDivider(palette: p),
              const SizedBox(height: 12),
              if (ctrl.briefingError.isNotEmpty) ...[
                Text(
                  ctrl.briefingError,
                  style: const TextStyle(
                    fontSize: 13,
                    color: NovaPalette.danger,
                  ),
                ),
                const SizedBox(height: 8),
              ],
              Text(
                ctrl.briefing.body,
                style: TextStyle(
                  fontSize: 14,
                  height: 1.55,
                  color: p.textPrimary,
                ),
              ),
              const SizedBox(height: 18),
              NovaPrimaryPillButton(
                label: 'Bacakan Ringkasan & Agenda',
                iconKey: 'mic_btn',
                onTap: () async {
                  final speech = agendaSpeech(
                    ctrl.attentionItems.map((e) => e.title).toList(),
                    ctrl.desktopOnline,
                    ctrl.proposals.length,
                  );
                  await ctrl.speakText('${ctrl.briefing.body}. $speech');
                },
              ),
              const SizedBox(height: 10),
              NovaPrimaryPillButton(
                label: ctrl.briefingLoading
                    ? 'Menyusun ulang...'
                    : 'Perbarui dari Berita Terkini',
                iconKey: 'globe',
                busy: ctrl.briefingLoading,
                onTap: () => ctrl.generateBriefing(),
              ),
              const SizedBox(height: 10),
              NovaSecondaryPillButton(
                palette: p,
                label: 'Tutup',
                onTap: () => Navigator.pop(ctx),
              ),
            ],
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.controller,
      builder: (context, _) {
        final NovaController ctrl = widget.controller;
        final NovaPalette p = ctrl.palette;

        return Scaffold(
          backgroundColor: p.background,
          body: NovaAmbientBackdrop(
            palette: p,
            child: Stack(
              children: [
                SafeArea(
                  bottom: false,
                  child: RepaintBoundary(
                    child: PageView(
                      controller: _pageCtrl,
                      physics: const BouncingScrollPhysics(),
                      onPageChanged: (idx) {
                        if (idx != _tabIndex && mounted) {
                          setState(() => _tabIndex = idx);
                        }
                      },
                      children: [
                        _KeepAliveTab(
                          child: _BerandaTab(
                            ctrl: ctrl,
                            onOpenVoice: _openVoiceAssistant,
                            onOpenModeTab: () => _selectTab(2),
                            onOpenAttention: (item) => item.id.isEmpty
                                ? _showNewCommandSheet()
                                : _openProposal(item),
                            onOpenBriefing: _openBriefingSheet,
                          ),
                        ),
                        _KeepAliveTab(
                          child: _TugasTab(
                            ctrl: ctrl,
                            onOpenProposal: _openProposal,
                            onAddCommand: _showNewCommandSheet,
                          ),
                        ),
                        _KeepAliveTab(
                          child: _ModeTab(
                            ctrl: ctrl,
                            onEditMode: _openEditMode,
                          ),
                        ),
                        _KeepAliveTab(
                          child: _PengaturanTab(
                            ctrl: ctrl,
                            onOpenGoogleAccount: () => _showInfoSheet(
                              'Akun Google',
                              ctrl.userEmail.isEmpty
                                  ? 'Masuk sebagai ${ctrl.displayName}'
                                  : 'Masuk sebagai ${ctrl.displayName}\n${ctrl.userEmail}',
                              extraAction: NovaPrimaryPillButton(
                                label: 'Keluar dari Akun Google',
                                onTap: () async {
                                  Navigator.pop(context);
                                  final prefs =
                                      await SharedPreferences.getInstance();
                                  await prefs.remove('confirmedGoogleAccount');
                                  if (ctrl.supabaseConfigured) {
                                    await Supabase.instance.client.auth.signOut();
                                  }
                                },
                              ),
                            ),
                            onOpenDesktopStatus: () => _showInfoSheet(
                              'Desktop ${ctrl.displayName}',
                              ctrl.desktopOnline
                                  ? 'Desktop sedang ONLINE dan terhubung lewat Supabase Cloud Relay. Anda bisa mengontrol PC dari HP meskipun beda jaringan Wi-Fi atau memakai data seluler (4G/5G).'
                                  : 'Desktop sedang OFFLINE. Pastikan aplikasi Nova Desktop berjalan di Windows PC. Perintah yang Anda kirim tetap mengantre di Supabase Cloud sampai PC menyala.',
                              extraAction: NovaPrimaryPillButton(
                                label: 'Muat Ulang Status',
                                onTap: () {
                                  Navigator.pop(context);
                                  ctrl.refreshAll();
                                },
                              ),
                            ),
                            onOpenServices: () => _showInfoSheet(
                              'Layanan terhubung',
                              '• Gmail & Google Kalender: dikelola aman terenkripsi di aplikasi Desktop.\n'
                              '• WhatsApp: menangkap ringkasan notifikasi penting & pesan gateway.\n'
                              '• Discord: merangkum info server/channel kampus sesuai aturan di Desktop.',
                            ),
                            onOpenUsageQuota: _showUsageQuotaSheet,
                            onOpenNotifPref: () => _showChoiceSheet(
                              'Notifikasi',
                              const [
                                'Hanya yang penting',
                                'Semua pengingat & tugas',
                                'Senyap saat mode fokus',
                              ],
                              ctrl.notificationPref,
                              ctrl.setNotificationPref,
                            ),
                            onOpenVoiceSettings: _openVoiceSettingsSheet,
                            onOpenVoiceLang: () => _showChoiceSheet(
                              'Suara & bahasa',
                              const [
                                'Otomatis · Indonesia / Inggris',
                                'Bahasa Indonesia',
                                'English (US)',
                              ],
                              ctrl.voiceLanguagePref,
                              ctrl.setVoiceLanguagePref,
                            ),
                            onOpenPillPos: () => _showChoiceSheet(
                              'Posisi Nova Pill',
                              const [
                                'Atas tengah · bisa diseret',
                                'Atas kanan · melayang',
                                'Bebas · ingat posisi geser',
                              ],
                              ctrl.pillPosition,
                              ctrl.setPillPosition,
                            ),
                            onOpenPermissions: () => _showPermissionsSheet(),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),

                // Floating Liquid Glass Bottom Nav Bar with soft fade scrim underneath
                Align(
                  alignment: Alignment.bottomCenter,
                  child: Container(
                    decoration: BoxDecoration(
                      gradient: LinearGradient(
                        begin: Alignment.topCenter,
                        end: Alignment.bottomCenter,
                        colors: [
                          p.background.withValues(alpha: 0.0),
                          p.background.withValues(alpha: 0.42),
                          p.background.withValues(alpha: 0.72),
                        ],
                        stops: const [0.0, 0.35, 1.0],
                      ),
                    ),
                    child: SafeArea(
                      top: false,
                      child: LiquidFloatingBottomNav(
                        palette: p,
                        currentIndex: _tabIndex,
                        pageOffset: _pageOffset.value,
                        pageOffsetListenable: _pageOffset,
                        onSelectTab: _selectTab,
                      ),
                    ),
                  ),
                ),

                // In-app floating pill removed per user request: Nova Pill ONLY floats
                // outside the app (via native Android NovaPillOverlayService on background).
              ],
            ),
          ),
        );
      },
    );
  }

  Future<void> _showUsageQuotaSheet() async {
    final p = widget.controller.palette;
    await showNovaGlassSheet<void>(
      context: context,
      palette: p,
      builder: (ctx) => AnimatedBuilder(
        animation: widget.controller,
        builder: (_, _) {
          final rows = widget.controller.usageSnapshot;
          return SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Batas penggunaan',
                  style: TextStyle(
                    fontSize: 18,
                    fontWeight: FontWeight.w600,
                    color: p.textPrimary,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  'Sisa kuota, pemakaian saat ini, dan jadwal reset per provider.',
                  style: TextStyle(fontSize: 13, color: p.textSecondary),
                ),
                const SizedBox(height: 12),
                for (final row in rows) ...[
                  LiquidGlassSurface(
                    palette: p,
                    borderRadius: 18,
                    subtle: true,
                    customShadow: const [],
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                '${row['label']}',
                                style: TextStyle(
                                  fontSize: 13,
                                  fontWeight: FontWeight.w600,
                                  color: p.textPrimary,
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Text(
                              '${row['remaining_display']}',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: row['rate_limited'] == true ||
                                        ((row['ratio'] as double) >= 0.7)
                                    ? NovaPalette.warning
                                    : NovaPalette.success,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        Text(
                          'Dipakai: ${row['used_display']} · Reset: ${row['reset_every']} (${row['reset_in']})',
                          style: TextStyle(
                            fontSize: 12,
                            color: p.textSecondary,
                          ),
                        ),
                        if (row['ratio'] is double && (row['ratio'] as double) > 0) ...[
                          const SizedBox(height: 6),
                          ClipRRect(
                            borderRadius: BorderRadius.circular(4),
                            child: LinearProgressIndicator(
                              value: row['ratio'] as double,
                              minHeight: 5,
                              backgroundColor:
                                  Colors.white.withValues(alpha: 0.12),
                              valueColor: AlwaysStoppedAnimation<Color>(
                                (row['ratio'] as double) >= 0.7
                                    ? NovaPalette.warning
                                    : NovaPalette.accent,
                              ),
                            ),
                          ),
                        ],
                        const SizedBox(height: 4),
                        Text(
                          '${row['note']}',
                          style: TextStyle(fontSize: 11, color: p.textDim),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 8),
                ],
                const SizedBox(height: 4),
                Text(
                  'Dihitung dari log lokal perangkat ini dengan batas referensi; saldo/kuota resmi mengikuti Google AI Studio & DeepSeek.',
                  style: TextStyle(fontSize: 11, color: p.textDim),
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(
                      child: NovaSecondaryPillButton(
                        palette: p,
                        label: 'Reset lokal',
                        height: 42,
                        onTap: () => widget.controller.resetUsageCounters(),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: NovaPrimaryPillButton(
                        label: 'Tutup',
                        height: 42,
                        onTap: () => Navigator.pop(ctx),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          );
        },
      ),
    );
  }

  Future<void> _showChoiceSheet(
    String title,
    List<String> options,
    String current,
    ValueChanged<String> onSelected,
  ) async {
    final p = widget.controller.palette;
    await showNovaGlassSheet<void>(
      context: context,
      palette: p,
      builder: (ctx) => Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: TextStyle(
              fontSize: 18,
              fontWeight: FontWeight.w600,
              color: p.textPrimary,
            ),
          ),
          const SizedBox(height: 12),
          for (final opt in options) ...[
            BouncyTap(
              onTap: () {
                onSelected(opt);
                Navigator.pop(ctx);
              },
              child: Container(
                margin: const EdgeInsets.only(bottom: 8),
                padding: const EdgeInsets.symmetric(
                  horizontal: 14,
                  vertical: 12,
                ),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(18),
                  color: opt == current
                      ? NovaPalette.accentFill
                      : p.inputFillBg,
                  border: Border.all(
                    color: opt == current
                        ? const Color(0x66FFFFFF)
                        : p.inputBorder,
                  ),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        opt,
                        style: TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w600,
                          color: opt == current
                              ? Colors.white
                              : p.textPrimary,
                        ),
                      ),
                    ),
                    if (opt == current)
                      const NovaSvgIcon(
                        'check',
                        size: 16,
                        color: Colors.white,
                      ),
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Future<void> _openVoiceSettingsSheet() async {
    final NovaController ctrl = widget.controller;
    await showNovaGlassSheet<void>(
      context: context,
      palette: ctrl.palette,
      maxHeightFraction: 0.86,
      builder: (ctx) => AnimatedBuilder(
        animation: ctrl,
        builder: (ctx, _) {
          final NovaPalette p = ctrl.palette;
          final NovaVoiceProfile active = ctrl.activeVoiceProfile;
          final List<NovaVoiceProfile> maleVoices =
              kNovaVoices.where((v) => v.isMale).toList();
          final List<NovaVoiceProfile> femaleVoices =
              kNovaVoices.where((v) => !v.isMale).toList();

          final String providerStatus = switch (ctrl.lastTtsProvider) {
            'edge-tts' => 'Mesin aktif: Edge Neural TTS (gratis, tanpa API key)',
            'gemini-tts' => 'Mesin aktif: Gemini TTS (server Supabase)',
            'device-tts' =>
              'Mode cadangan perangkat aktif (cek koneksi internet)',
            _ => 'Ketuk tombol Coba pada suara mana pun untuk mendengar.',
          };

          Widget buildVoiceRow(NovaVoiceProfile v) {
            final bool selected = v.id == active.id;
            final bool playing = ctrl.previewingVoiceId == v.id;
            return BouncyTap(
              onTap: () => ctrl.setVoiceProfileId(v.id),
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 220),
                margin: const EdgeInsets.only(bottom: 8),
                padding: const EdgeInsets.fromLTRB(14, 11, 10, 11),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(20),
                  color: selected
                      ? NovaPalette.accent.withValues(alpha: p.isDark ? 0.28 : 0.14)
                      : p.inputFillBg,
                  border: Border.all(
                    color: selected
                        ? NovaPalette.accent
                        : p.inputBorder,
                    width: selected ? 1.4 : 1.0,
                  ),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Flexible(
                                child: Text(
                                  v.displayName,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(
                                    fontSize: 14,
                                    fontWeight: FontWeight.w600,
                                    color: p.textPrimary,
                                  ),
                                ),
                              ),
                              const SizedBox(width: 8),
                              Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 8,
                                  vertical: 2,
                                ),
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(10),
                                  color: selected
                                      ? NovaPalette.accentFill
                                      : p.cardSubtleBg,
                                  border: Border.all(
                                    color: selected
                                        ? const Color(0x55FFFFFF)
                                        : p.divider,
                                  ),
                                ),
                                child: Text(
                                  v.badge,
                                  style: TextStyle(
                                    fontSize: 10,
                                    fontWeight: FontWeight.w600,
                                    color: selected
                                        ? Colors.white
                                        : p.textSecondary,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 3),
                          Text(
                            v.description,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              fontSize: 12,
                              color: p.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 8),
                    if (selected)
                      Padding(
                        padding: const EdgeInsets.only(right: 6),
                        child: NovaSvgIcon(
                          'check',
                          size: 16,
                          color: p.isDark ? Colors.white : NovaPalette.accent,
                        ),
                      ),
                    BouncyTap(
                      onTap: () => ctrl.previewVoice(v),
                      pressedScale: 0.92,
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 10,
                          vertical: 7,
                        ),
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(16),
                          color: playing
                              ? NovaPalette.danger.withValues(alpha: 0.88)
                              : NovaPalette.accentFill,
                          border: Border.all(
                            color: const Color(0x55FFFFFF),
                          ),
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            NovaSvgIcon(
                              playing ? 'stop' : 'mic_btn',
                              size: 13,
                              color: Colors.white,
                            ),
                            const SizedBox(width: 4),
                            Text(
                              playing ? 'Stop' : 'Coba',
                              style: const TextStyle(
                                fontSize: 11,
                                fontWeight: FontWeight.w600,
                                color: Colors.white,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            );
          }

          return Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  NovaIconCircle(
                    palette: p,
                    iconKey: 'mic_small',
                    size: 40,
                    iconSize: 18,
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Pengaturan suara',
                          style: TextStyle(
                            fontSize: 19,
                            fontWeight: FontWeight.w600,
                            letterSpacing: -0.3,
                            color: p.textPrimary,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          'Bilingual Indonesia & Inggris · Gratis tanpa Google TTS',
                          style: TextStyle(
                            fontSize: 12,
                            color: p.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              NovaDivider(palette: p),
              const SizedBox(height: 12),
              Text(
                'Kecepatan suara',
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: p.textPrimary,
                ),
              ),
              const SizedBox(height: 8),
              LiquidSegmentedSlider<NovaSpeechRate>(
                palette: p,
                options: NovaSpeechRate.values,
                selected: ctrl.speechRate,
                labelBuilder: (r) => r.label,
                onChanged: ctrl.setSpeechRate,
              ),
              const SizedBox(height: 12),
              Text(
                'Bahasa pratinjau (uji ID & EN)',
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  color: p.textPrimary,
                ),
              ),
              const SizedBox(height: 8),
              LiquidSegmentedSlider<String>(
                palette: p,
                options: const ['id', 'en'],
                selected: ctrl.voicePreviewLang,
                labelBuilder: (code) =>
                    code == 'en' ? 'English' : 'Indonesia',
                onChanged: ctrl.setVoicePreviewLang,
              ),
              const SizedBox(height: 14),
              Text(
                'Pria & Jarvis',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  letterSpacing: 0.4,
                  color: p.textSecondary,
                ),
              ),
              const SizedBox(height: 8),
              for (final v in maleVoices) buildVoiceRow(v),
              const SizedBox(height: 6),
              Text(
                'Wanita',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  letterSpacing: 0.4,
                  color: p.textSecondary,
                ),
              ),
              const SizedBox(height: 8),
              for (final v in femaleVoices) buildVoiceRow(v),
              const SizedBox(height: 6),
              Text(
                providerStatus,
                style: TextStyle(
                  fontSize: 11,
                  color: ctrl.lastTtsProvider == 'device-tts'
                      ? NovaPalette.warning
                      : p.textDim,
                ),
              ),
              const SizedBox(height: 14),
              NovaPrimaryPillButton(
                label: ctrl.previewingVoiceId == active.id
                    ? 'Hentikan pratinjau'
                    : 'Uji ${active.displayName} (${ctrl.voicePreviewLang.toUpperCase()})',
                iconKey: ctrl.previewingVoiceId == active.id
                    ? 'stop'
                    : 'mic_btn',
                onTap: () => ctrl.previewVoice(active),
              ),
              const SizedBox(height: 10),
              NovaSecondaryPillButton(
                palette: p,
                label: 'Tutup',
                onTap: () {
                  ctrl.stopSpeech();
                  Navigator.pop(ctx);
                },
              ),
            ],
          );
        },
      ),
    );
  }
}

/// `02 · Beranda` (Dark) & `09 · Beranda terang` (Light) tab.
class _BerandaTab extends StatelessWidget {
  const _BerandaTab({
    required this.ctrl,
    required this.onOpenVoice,
    required this.onOpenModeTab,
    required this.onOpenAttention,
    required this.onOpenBriefing,
  });

  final NovaController ctrl;
  final VoidCallback onOpenVoice;
  final VoidCallback onOpenModeTab;
  final ValueChanged<NovaAttentionItem> onOpenAttention;
  final VoidCallback onOpenBriefing;

  String _greeting() {
    final h = DateTime.now().hour;
    if (h < 11) return 'Pagi';
    if (h < 15) return 'Siang';
    if (h < 18) return 'Sore';
    return 'Malam';
  }

  String _indonesianDate() {
    const days = [
      'Senin',
      'Selasa',
      'Rabu',
      'Kamis',
      'Jumat',
      'Sabtu',
      'Minggu',
    ];
    const months = [
      'Jan',
      'Feb',
      'Mar',
      'Apr',
      'Mei',
      'Jun',
      'Jul',
      'Agu',
      'Sep',
      'Okt',
      'Nov',
      'Des',
    ];
    final now = DateTime.now();
    return '${days[now.weekday - 1]}, ${now.day} ${months[now.month - 1]} · Surabaya';
  }

  @override
  Widget build(BuildContext context) {
    final p = ctrl.palette;
    final mode = ctrl.activeMode;
    final list = ctrl.attentionItems;

    return RefreshIndicator(
      color: NovaPalette.accent,
      onRefresh: ctrl.refreshAll,
      child: ListView(
        scrollCacheExtent: const ScrollCacheExtent.pixels(600),
        physics: const AlwaysScrollableScrollPhysics(
          parent: BouncingScrollPhysics(),
        ),
        padding: const EdgeInsets.fromLTRB(24, 4, 24, 118),
        children: [
          // Top bar (`NOVA` + Desktop Online badge)
          SizedBox(
            height: 48,
            child: Row(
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
                const Spacer(),
                NovaStatusBadge(
                  palette: p,
                  label: ctrl.desktopOnline
                      ? 'Desktop Online'
                      : 'Desktop Offline',
                  active: ctrl.desktopOnline,
                  onTap: ctrl.refreshAll,
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Text(
            _indonesianDate(),
            style: TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w500,
              color: p.textPrimary,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            '${_greeting()}, ${ctrl.displayName}.',
            style: TextStyle(
              fontSize: 38,
              height: 1.05,
              fontWeight: FontWeight.w600,
              letterSpacing: -1.52,
              color: p.textPrimary,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            'Ini yang perlu kamu perhatikan hari ini.',
            style: TextStyle(fontSize: 14, color: p.textSecondary),
          ),
          const SizedBox(height: 16),

          // Active Mode Pill Card (`Fokus belajar`)
          BouncyTap(
            onTap: onOpenModeTab,
            child: LiquidGlassSurface(
              palette: p,
              borderRadius: 24,
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              child: Row(
                children: [
                  NovaSvgIcon(
                    mode.theme == 'dark' ? 'moon' : 'sun',
                    size: 16,
                    color: p.textPrimary,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          mode.name,
                          style: TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                            color: p.textPrimary,
                          ),
                        ),
                        Text(
                          mode.dnd
                              ? 'Jangan ganggu aktif'
                              : 'Notifikasi normal aktif',
                          style: TextStyle(
                            fontSize: 11,
                            color: p.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                  NovaChevronCircle(palette: p),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),

          // Kendali suara Hero Card (`Bicara ke Nova` + 112x112 Orb)
          BouncyTap(
            onTap: onOpenVoice,
            child: LiquidGlassSurface(
              palette: p,
              borderRadius: 24,
              highlight: true,
              padding: const EdgeInsets.fromLTRB(16, 14, 12, 14),
              child: Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Kanal Suara',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w500,
                            color: p.textPrimary,
                          ),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          'Bicara ke Nova',
                          style: TextStyle(
                            fontSize: 19,
                            fontWeight: FontWeight.w600,
                            letterSpacing: -0.5,
                            color: p.textPrimary,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          'Beri perintah dengan suara atau teks.',
                          style: TextStyle(
                            fontSize: 14,
                            height: 1.45,
                            color: p.textSecondary,
                          ),
                        ),
                        const SizedBox(height: 8),
                        Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            NovaSvgIcon(
                              'mic_btn',
                              size: 15,
                              color: p.textPrimary,
                            ),
                            const SizedBox(width: 5),
                            Text(
                              'Buka asisten',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: p.textPrimary,
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 10),
                  Hero(
                    tag: 'nova-voice-orb',
                    child: NovaBouncyOrb(
                      palette: p,
                      size: 112,
                      iconKey: 'mic_orb',
                      onTap: onOpenVoice,
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),

          // Perlu perhatian Card
          LiquidGlassSurface(
            palette: p,
            borderRadius: 24,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _CardHeaderRow(
                  palette: p,
                  title: 'Perlu perhatian',
                  trailing: list.length.toString().padLeft(2, '0'),
                ),
                const SizedBox(height: 8),
                NovaDivider(palette: p),
                if (list.isEmpty)
                  BouncyTap(
                    onTap: () => onOpenAttention(
                      const NovaAttentionItem(
                        id: '',
                        title: 'Catat tugas baru',
                        subtitle: '',
                        origin: 'Mobile',
                        iconKey: 'plus',
                        sourceTable: 'none',
                        isProposal: false,
                      ),
                    ),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(vertical: 14),
                      child: Row(
                        children: [
                          NovaIconCircle(palette: p, iconKey: 'plus'),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'Semua agenda beres',
                                  style: TextStyle(
                                    fontSize: 14,
                                    fontWeight: FontWeight.w600,
                                    color: p.textPrimary,
                                  ),
                                ),
                                Text(
                                  'Ketuk untuk kirim tugas atau catatan ke laptop.',
                                  style: TextStyle(
                                    fontSize: 12,
                                    color: p.textSecondary,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          NovaChevronCircle(palette: p),
                        ],
                      ),
                    ),
                  )
                else
                  for (int i = 0; i < list.length && i < 4; i++) ...[
                    if (i > 0) NovaDivider(palette: p),
                    BouncyTap(
                      onTap: () => onOpenAttention(list[i]),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 11),
                        child: Row(
                          children: [
                            NovaIconCircle(palette: p, iconKey: list[i].iconKey),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    list[i].title,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      fontSize: 14,
                                      fontWeight: FontWeight.w600,
                                      color: p.textPrimary,
                                    ),
                                  ),
                                  Text(
                                    list[i].subtitle,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      fontSize: 12,
                                      color: p.textSecondary,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(width: 8),
                            NovaChevronCircle(palette: p),
                          ],
                        ),
                      ),
                    ),
                  ],
              ],
            ),
          ),
          const SizedBox(height: 16),

          // Briefing harian Card
          LiquidGlassSurface(
            palette: p,
            borderRadius: 24,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _CardHeaderRow(
                  palette: p,
                  title: 'Briefing harian',
                  trailing: ctrl.briefing.timeLabel,
                ),
                const SizedBox(height: 8),
                NovaDivider(palette: p),
                BouncyTap(
                  onTap: onOpenBriefing,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 11),
                    child: Row(
                      children: [
                        NovaIconCircle(palette: p, iconKey: 'globe'),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                ctrl.briefing.title,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: TextStyle(
                                  fontSize: 14,
                                  fontWeight: FontWeight.w600,
                                  color: p.textPrimary,
                                ),
                              ),
                              Text(
                                ctrl.briefing.subtitle,
                                style: TextStyle(
                                  fontSize: 12,
                                  color: p.textSecondary,
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 8),
                        NovaChevronCircle(palette: p),
                      ],
                    ),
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

/// `04 · Tugas` tab (`Menunggu persetujuan`, `Sedang berjalan` progress bar, `Selesai`, & quick command button).
class _TugasTab extends StatelessWidget {
  const _TugasTab({
    required this.ctrl,
    required this.onOpenProposal,
    required this.onAddCommand,
  });

  final NovaController ctrl;
  final ValueChanged<NovaAttentionItem> onOpenProposal;
  final VoidCallback onAddCommand;

  @override
  Widget build(BuildContext context) {
    final p = ctrl.palette;
    final proposals = ctrl.proposals;
    final running = ctrl.runningItems;
    final completed = ctrl.completedItems;

    return RefreshIndicator(
      color: NovaPalette.accent,
      onRefresh: ctrl.refreshAll,
      child: ListView(
        scrollCacheExtent: const ScrollCacheExtent.pixels(600),
        physics: const AlwaysScrollableScrollPhysics(
          parent: BouncingScrollPhysics(),
        ),
        padding: const EdgeInsets.fromLTRB(24, 4, 24, 118),
        children: [
          SizedBox(
            height: 48,
            child: Row(
              children: [
                NovaSvgIcon('tasks_hdr', size: 22, color: p.textPrimary),
                const SizedBox(width: 8),
                Text(
                  'Tugas',
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w600,
                    color: p.textPrimary,
                  ),
                ),
                const Spacer(),
                BouncyTap(
                  onTap: onAddCommand,
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 12,
                      vertical: 6,
                    ),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(16),
                      color: NovaPalette.accentFill,
                      border: Border.all(color: const Color(0x66FFFFFF)),
                    ),
                    child: const Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        NovaSvgIcon('plus', size: 14, color: Colors.white),
                        SizedBox(width: 5),
                        Text(
                          'Catat Tugas',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: Colors.white,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Text(
            'Antrian Desktop',
            style: TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w500,
              color: p.textPrimary,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            'Tugas Nova',
            style: TextStyle(
              fontSize: 38,
              height: 1.05,
              fontWeight: FontWeight.w600,
              letterSpacing: -1.52,
              color: p.textPrimary,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            'Lihat progres dan tinjau tindakan sebelum Nova menjalankannya.',
            style: TextStyle(fontSize: 14, color: p.textSecondary),
          ),
          const SizedBox(height: 16),

          // Menunggu persetujuan Card
          LiquidGlassSurface(
            palette: p,
            borderRadius: 24,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _CardHeaderRow(
                  palette: p,
                  title: 'Menunggu persetujuan',
                  trailing: proposals.length.toString().padLeft(2, '0'),
                ),
                const SizedBox(height: 8),
                NovaDivider(palette: p),
                if (proposals.isEmpty)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 14),
                    child: Text(
                      'Tidak ada usulan yang menunggu keputusan.',
                      style: TextStyle(fontSize: 13, color: p.textSecondary),
                    ),
                  )
                else
                  for (int i = 0; i < proposals.length; i++) ...[
                    if (i > 0) NovaDivider(palette: p),
                    BouncyTap(
                      onTap: () => onOpenProposal(proposals[i]),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 11),
                        child: Row(
                          children: [
                            NovaIconCircle(
                              palette: p,
                              iconKey: proposals[i].iconKey,
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    proposals[i].title,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      fontSize: 14,
                                      fontWeight: FontWeight.w600,
                                      color: p.textPrimary,
                                    ),
                                  ),
                                  Text(
                                    proposals[i].subtitle,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      fontSize: 12,
                                      color: p.textSecondary,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(width: 8),
                            NovaChevronCircle(palette: p),
                          ],
                        ),
                      ),
                    ),
                  ],
              ],
            ),
          ),
          const SizedBox(height: 16),

          // Sedang berjalan Card (with LiquidProgressBar)
          LiquidGlassSurface(
            palette: p,
            borderRadius: 24,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _CardHeaderRow(
                  palette: p,
                  title: 'Sedang berjalan',
                  trailing: running.length.toString().padLeft(2, '0'),
                ),
                const SizedBox(height: 8),
                NovaDivider(palette: p),
                if (running.isEmpty)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 14),
                    child: Text(
                      'Belum ada tugas latar belakang yang berjalan.',
                      style: TextStyle(fontSize: 13, color: p.textSecondary),
                    ),
                  )
                else
                  for (final job in running) ...[
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 10),
                      child: Column(
                        children: [
                          Row(
                            children: [
                              NovaIconCircle(palette: p, iconKey: job.iconKey),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      job.title,
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                      style: TextStyle(
                                        fontSize: 14,
                                        fontWeight: FontWeight.w600,
                                        color: p.textPrimary,
                                      ),
                                    ),
                                    Text(
                                      job.subtitle,
                                      style: TextStyle(
                                        fontSize: 12,
                                        color: p.textSecondary,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                              Text(
                                '${(job.progress * 100).round()}%',
                                style: TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w500,
                                  color: p.textPrimary,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 8),
                          LiquidProgressBar(progress: job.progress),
                        ],
                      ),
                    ),
                  ],
              ],
            ),
          ),
          const SizedBox(height: 16),

          // Selesai Card
          LiquidGlassSurface(
            palette: p,
            borderRadius: 24,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _CardHeaderRow(
                  palette: p,
                  title: 'Selesai',
                  trailing: completed.isEmpty ? 'Hari Ini' : '${completed.length}',
                ),
                const SizedBox(height: 8),
                NovaDivider(palette: p),
                if (completed.isEmpty)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 14),
                    child: Text(
                      'Tugas yang telah diselesaikan akan tampil di sini.',
                      style: TextStyle(fontSize: 13, color: p.textSecondary),
                    ),
                  )
                else
                  for (int i = 0; i < completed.length && i < 6; i++) ...[
                    if (i > 0) NovaDivider(palette: p),
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 11),
                      child: Row(
                        children: [
                          NovaIconCircle(palette: p, iconKey: 'check'),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  completed[i].title,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(
                                    fontSize: 14,
                                    fontWeight: FontWeight.w600,
                                    color: p.textPrimary,
                                  ),
                                ),
                                Text(
                                  completed[i].subtitle,
                                  style: TextStyle(
                                    fontSize: 12,
                                    color: p.textSecondary,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          NovaChevronCircle(palette: p),
                        ],
                      ),
                    ),
                  ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// `06 · Mode` tab (`Mode Aktif`, `Mode tersimpan`, `+ Buat mode baru`).
class _ModeTab extends StatelessWidget {
  const _ModeTab({
    required this.ctrl,
    required this.onEditMode,
  });

  final NovaController ctrl;
  final ValueChanged<NovaModeItem?> onEditMode;

  @override
  Widget build(BuildContext context) {
    final p = ctrl.palette;
    final active = ctrl.activeMode;
    final saved = ctrl.modes.where((m) => m.id != active.id).toList();

    return ListView(
      scrollCacheExtent: const ScrollCacheExtent.pixels(600),
      physics: const BouncingScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(24, 4, 24, 118),
      children: [
        SizedBox(
          height: 48,
          child: Row(
            children: [
              NovaSvgIcon('modes_hdr', size: 22, color: p.textPrimary),
              const SizedBox(width: 8),
              Text(
                'Mode',
                style: TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w600,
                  color: p.textPrimary,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        Text(
          'Rutinitas Pribadi',
          style: TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w500,
            color: p.textPrimary,
          ),
        ),
        const SizedBox(height: 6),
        Text(
          'Mode saya',
          style: TextStyle(
            fontSize: 38,
            height: 1.05,
            fontWeight: FontWeight.w600,
            letterSpacing: -1.52,
            color: p.textPrimary,
          ),
        ),
        const SizedBox(height: 6),
        Text(
          'Ganti tema desktop, aturan notifikasi, dan musik sekaligus.',
          style: TextStyle(fontSize: 14, color: p.textSecondary),
        ),
        const SizedBox(height: 16),

        // Mode Aktif Highlighted Card
        LiquidGlassSurface(
          palette: p,
          borderRadius: 24,
          highlight: true,
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Mode Aktif',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w500,
                  color: p.textPrimary,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                active.name,
                style: TextStyle(
                  fontSize: 27,
                  fontWeight: FontWeight.w600,
                  letterSpacing: -1.0,
                  color: p.textPrimary,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                'Tema ${active.theme == 'dark' ? 'gelap' : 'terang'} · ${active.dnd ? 'Jangan ganggu aktif' : 'Notifikasi normal'}\nYouTube Music: ${active.playlistLabel}',
                style: TextStyle(
                  fontSize: 14,
                  height: 1.45,
                  color: p.textSecondary,
                ),
              ),
              const SizedBox(height: 14),
              NovaSecondaryPillButton(
                palette: p,
                label: 'Edit mode',
                onTap: () => onEditMode(active),
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),

        // Mode tersimpan Card
        LiquidGlassSurface(
          palette: p,
          borderRadius: 24,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _CardHeaderRow(
                palette: p,
                title: 'Mode tersimpan',
                trailing: saved.length.toString().padLeft(2, '0'),
              ),
              const SizedBox(height: 8),
              NovaDivider(palette: p),
              for (int i = 0; i < saved.length; i++) ...[
                if (i > 0) NovaDivider(palette: p),
                BouncyTap(
                  onTap: () => ctrl.activateMode(saved[i]),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 11),
                    child: Row(
                      children: [
                        NovaIconCircle(
                          palette: p,
                          iconKey:
                              saved[i].theme == 'light' ? 'sun' : 'modes_hdr',
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                saved[i].name,
                                style: TextStyle(
                                  fontSize: 14,
                                  fontWeight: FontWeight.w600,
                                  color: p.textPrimary,
                                ),
                              ),
                              Text(
                                'Tema ${saved[i].theme == 'dark' ? 'gelap' : 'terang'} · ${saved[i].playlistLabel}',
                                style: TextStyle(
                                  fontSize: 12,
                                  color: p.textSecondary,
                                ),
                              ),
                            ],
                          ),
                        ),
                        GestureDetector(
                          onTap: () => onEditMode(saved[i]),
                          child: NovaChevronCircle(palette: p),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: 16),

        // Buat mode baru Primary Pill
        NovaPrimaryPillButton(
          label: 'Buat mode baru',
          iconKey: 'plus',
          onTap: () => onEditMode(null),
        ),
      ],
    );
  }
}

/// `08 · Pengaturan` tab (`Akun & koneksi`, `Preferensi`, `Efek kaca` slider, `Nova Pill` preview & controls).
class _PengaturanTab extends StatelessWidget {
  const _PengaturanTab({
    required this.ctrl,
    required this.onOpenGoogleAccount,
    required this.onOpenDesktopStatus,
    required this.onOpenServices,
    required this.onOpenUsageQuota,
    required this.onOpenNotifPref,
    required this.onOpenVoiceSettings,
    required this.onOpenVoiceLang,
    required this.onOpenPillPos,
    required this.onOpenPermissions,
  });

  final NovaController ctrl;
  final VoidCallback onOpenGoogleAccount;
  final VoidCallback onOpenDesktopStatus;
  final VoidCallback onOpenServices;
  final VoidCallback onOpenUsageQuota;
  final VoidCallback onOpenNotifPref;
  final VoidCallback onOpenVoiceSettings;
  final VoidCallback onOpenVoiceLang;
  final VoidCallback onOpenPillPos;
  final VoidCallback onOpenPermissions;

  @override
  Widget build(BuildContext context) {
    final p = ctrl.palette;
    return ListView(
      scrollCacheExtent: const ScrollCacheExtent.pixels(600),
      physics: const BouncingScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(24, 4, 24, 118),
      children: [
        SizedBox(
          height: 48,
          child: Row(
            children: [
              NovaSvgIcon('settings_hdr', size: 22, color: p.textPrimary),
              const SizedBox(width: 8),
              Text(
                'Pengaturan',
                style: TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w600,
                  color: p.textPrimary,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        Text(
          'Pengaturan',
          style: TextStyle(
            fontSize: 38,
            height: 1.05,
            fontWeight: FontWeight.w600,
            letterSpacing: -1.52,
            color: p.textPrimary,
          ),
        ),
        const SizedBox(height: 6),
        Text(
          'Kelola akun, koneksi, dan cara Nova menghubungimu.',
          style: TextStyle(fontSize: 14, color: p.textSecondary),
        ),
        const SizedBox(height: 16),

        // Akun & koneksi Card
        LiquidGlassSurface(
          palette: p,
          borderRadius: 24,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Akun & koneksi',
                style: TextStyle(
                  fontSize: 17,
                  fontWeight: FontWeight.w600,
                  letterSpacing: -0.3,
                  color: p.textPrimary,
                ),
              ),
              const SizedBox(height: 8),
              NovaDivider(palette: p),
              _SettingsRow(
                palette: p,
                iconKey: 'shield',
                title: 'Akun Google',
                subtitle: 'Masuk sebagai ${ctrl.displayName}',
                onTap: onOpenGoogleAccount,
              ),
              NovaDivider(palette: p),
              _SettingsRow(
                palette: p,
                iconKey: 'monitor',
                title: 'Desktop ${ctrl.displayName}',
                subtitle: 'Lintas jaringan · Supabase Cloud',
                trailingText: ctrl.desktopOnline ? 'Online' : 'Offline',
                onTap: onOpenDesktopStatus,
              ),
              NovaDivider(palette: p),
              _SettingsRow(
                palette: p,
                iconKey: 'chat',
                title: 'Layanan terhubung',
                subtitle: 'Gmail, Kalender, WhatsApp, Discord',
                onTap: onOpenServices,
              ),
              NovaDivider(palette: p),
              _SettingsRow(
                palette: p,
                iconKey: 'clock',
                title: 'Batas penggunaan',
                subtitle: 'Sisa kuota, pemakaian & jadwal reset',
                onTap: onOpenUsageQuota,
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),

        // Preferensi Card (`Tampilan`, `Efek kaca` slider, `Notifikasi`, `Suara & bahasa`)
        LiquidGlassSurface(
          palette: p,
          borderRadius: 24,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Preferensi',
                style: TextStyle(
                  fontSize: 17,
                  fontWeight: FontWeight.w600,
                  letterSpacing: -0.3,
                  color: p.textPrimary,
                ),
              ),
              const SizedBox(height: 8),
              NovaDivider(palette: p),
              _SettingsRow(
                palette: p,
                iconKey: ctrl.darkMode ? 'moon' : 'sun',
                title: 'Tampilan',
                subtitle: ctrl.darkMode
                    ? 'Gelap · Bisa beralih ke terang'
                    : 'Terang · Bisa beralih ke gelap',
                onTap: () => ctrl.setDarkMode(!ctrl.darkMode),
              ),
              NovaDivider(palette: p),
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Efek kaca',
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w600,
                        color: p.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      'Intensitas blur dan kilau permukaan',
                      style: TextStyle(fontSize: 12, color: p.textSecondary),
                    ),
                    const SizedBox(height: 10),
                    LiquidSegmentedSlider<NovaGlassEffect>(
                      palette: p,
                      options: NovaGlassEffect.values,
                      selected: ctrl.glassEffect,
                      labelBuilder: (e) => e.label,
                      onChanged: ctrl.setGlassEffect,
                    ),
                  ],
                ),
              ),
              NovaDivider(palette: p),
              _SettingsRow(
                palette: p,
                iconKey: 'bell',
                title: 'Notifikasi',
                subtitle: ctrl.notificationPref,
                onTap: onOpenNotifPref,
              ),
              NovaDivider(palette: p),
              _SettingsRow(
                palette: p,
                iconKey: 'mic_small',
                title: 'Pengaturan suara',
                subtitle:
                    '${ctrl.activeVoiceProfile.displayName} · ${ctrl.speechRate.label}',
                onTap: onOpenVoiceSettings,
              ),
              NovaDivider(palette: p),
              _SettingsRow(
                palette: p,
                iconKey: 'globe',
                title: 'Suara & bahasa',
                subtitle: ctrl.voiceLanguagePref,
                onTap: onOpenVoiceLang,
              ),
              NovaDivider(palette: p),
              _SettingsRow(
                palette: p,
                iconKey: 'shield',
                title: 'Izin & overlay sistem',
                subtitle: ctrl.hasCoreMobilePermissions
                    ? 'Semua izin aktif (overlay, penyimpanan, mikrofon)'
                    : 'Ketuk untuk izinkan tampil di atas aplikasi & penyimpanan',
                onTap: onOpenPermissions,
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),

        // Nova Pill Card (`Selalu aktif`, live preview, toggles, `Ukuran` slider)
        LiquidGlassSurface(
          palette: p,
          borderRadius: 24,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _CardHeaderRow(
                palette: p,
                title: 'Nova Pill',
                trailing: ctrl.pillEnabled ? 'Selalu aktif' : 'Nonaktif',
              ),
              const SizedBox(height: 8),
              NovaDivider(palette: p),
              const SizedBox(height: 8),
              LiquidGlassSurface(
                palette: p,
                borderRadius: 20,
                subtle: true,
                customShadow: const [],
                padding: const EdgeInsets.symmetric(vertical: 16, horizontal: 10),
                child: Column(
                  children: [
                    Center(
                      child: NovaPillCapsuleCard(
                        state: ctrl.pillState,
                        sizePreset: ctrl.pillSize,
                        answerText: ctrl.pillAnswerText,
                        answerSeconds: ctrl.pillAnswerSeconds,
                        voiceLevel: ctrl.voiceLevel,
                        onMicTap: () {
                          ctrl.setPillState(
                            ctrl.pillState == NovaPillVisualState.listening
                                ? NovaPillVisualState.approval
                                : NovaPillVisualState.listening,
                          );
                        },
                        onStopTap: () =>
                            ctrl.setPillState(NovaPillVisualState.idle),
                        onApprove: () =>
                            ctrl.setPillState(NovaPillVisualState.idle),
                        onReject: () =>
                            ctrl.setPillState(NovaPillVisualState.idle),
                        onExpandFromDot: () =>
                            ctrl.setPillState(NovaPillVisualState.idle),
                      ),
                    ),
                    const SizedBox(height: 10),
                    Text(
                      switch (ctrl.pillState) {
                        NovaPillVisualState.idle =>
                          'Pratinjau · keadaan diam (ketuk mik untuk uji)',
                        NovaPillVisualState.listening =>
                          'Pratinjau · mendengarkan (ketuk mik lagi untuk usulan)',
                        NovaPillVisualState.thinking =>
                          'Pratinjau · Nova sedang berpikir',
                        NovaPillVisualState.speaking =>
                          'Pratinjau · Nova sedang berbicara',
                        NovaPillVisualState.waitingApproval =>
                          'Pratinjau · menunggu persetujuan',
                        NovaPillVisualState.error => 'Pratinjau · terjadi kesalahan',
                        NovaPillVisualState.approval =>
                          'Pratinjau · meminta persetujuan',
                        NovaPillVisualState.answer =>
                          'Pratinjau · kartu jawaban Nova',
                        NovaPillVisualState.compactDot =>
                          'Pratinjau · titik kecil mengambang',
                      },
                      style: TextStyle(fontSize: 12, color: p.textDim),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 6),
              // Tampilkan Nova Pill switch
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 10),
                child: Row(
                  children: [
                    NovaIconCircle(palette: p, iconKey: 'eye'),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'Tampilkan Nova Pill',
                            style: TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w600,
                              color: p.textPrimary,
                            ),
                          ),
                          Text(
                            'Melayang di atas aplikasi lain',
                            style: TextStyle(
                              fontSize: 12,
                              color: p.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                    LiquidToggleSwitch(
                      value: ctrl.pillEnabled,
                      palette: p,
                      onChanged: ctrl.setPillEnabled,
                    ),
                  ],
                ),
              ),
              // Ukuran slider (`Kecil | Sedang | Besar`)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Ukuran',
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w600,
                        color: p.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      'Tinggi kapsul dan tombol',
                      style: TextStyle(fontSize: 12, color: p.textSecondary),
                    ),
                    const SizedBox(height: 8),
                    LiquidSegmentedSlider<NovaPillSize>(
                      palette: p,
                      options: NovaPillSize.values,
                      selected: ctrl.pillSize,
                      labelBuilder: (s) => s.label,
                      onChanged: ctrl.setPillSize,
                    ),
                  ],
                ),
              ),
              _SettingsRow(
                palette: p,
                iconKey: 'move',
                title: 'Posisi',
                subtitle: ctrl.pillPosition,
                onTap: onOpenPillPos,
              ),
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 10),
                child: Row(
                  children: [
                    NovaIconCircle(palette: p, iconKey: 'clock'),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'Mengecil otomatis',
                            style: TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w600,
                              color: p.textPrimary,
                            ),
                          ),
                          Text(
                            'Tetap tampil penuh (tanpa tutup otomatis)',
                            style: TextStyle(
                              fontSize: 12,
                              color: p.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                    LiquidToggleSwitch(
                      value: ctrl.pillAutoShrink,
                      palette: p,
                      onChanged: ctrl.setPillAutoShrink,
                    ),
                  ],
                ),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 10),
                child: Row(
                  children: [
                    NovaIconCircle(palette: p, iconKey: 'shield'),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'Izin tampil di atas aplikasi lain',
                            style: TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w600,
                              color: p.textPrimary,
                            ),
                          ),
                          Text(
                            'Dibutuhkan agar kapsul muncul',
                            style: TextStyle(
                              fontSize: 12,
                              color: p.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                    Text(
                      'Diizinkan',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w500,
                        color: p.textMuted,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _CardHeaderRow extends StatelessWidget {
  const _CardHeaderRow({
    required this.palette,
    required this.title,
    required this.trailing,
  });

  final NovaPalette palette;
  final String title;
  final String trailing;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Expanded(
          child: Text(
            title,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontSize: 17,
              fontWeight: FontWeight.w600,
              letterSpacing: -0.3,
              color: palette.textPrimary,
            ),
          ),
        ),
        const SizedBox(width: 8),
        Text(
          trailing,
          style: TextStyle(
            fontSize: 12,
            fontWeight: FontWeight.w500,
            color: palette.textMuted,
          ),
        ),
      ],
    );
  }
}

class _SettingsRow extends StatelessWidget {
  const _SettingsRow({
    required this.palette,
    required this.iconKey,
    required this.title,
    required this.subtitle,
    required this.onTap,
    this.trailingText,
  });

  final NovaPalette palette;
  final String iconKey;
  final String title;
  final String subtitle;
  final VoidCallback onTap;
  final String? trailingText;

  @override
  Widget build(BuildContext context) {
    return BouncyTap(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 11),
        child: Row(
          children: [
            NovaIconCircle(palette: palette, iconKey: iconKey),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w600,
                      color: palette.textPrimary,
                    ),
                  ),
                  Text(
                    subtitle,
                    style: TextStyle(
                      fontSize: 12,
                      color: palette.textSecondary,
                    ),
                  ),
                ],
              ),
            ),
            if (trailingText != null) ...[
              Text(
                trailingText!,
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w500,
                  color: palette.textPrimary,
                ),
              ),
              const SizedBox(width: 8),
            ],
            NovaChevronCircle(palette: palette),
          ],
        ),
      ),
    );
  }
}

/// Keeps each PageView tab alive and isolated in its own GPU repaint layer
/// so switching tabs and scrolling stay fluid at 120 Hz.
class _KeepAliveTab extends StatefulWidget {
  const _KeepAliveTab({required this.child});

  final Widget child;

  @override
  State<_KeepAliveTab> createState() => _KeepAliveTabState();
}

class _KeepAliveTabState extends State<_KeepAliveTab>
    with AutomaticKeepAliveClientMixin {
  @override
  bool get wantKeepAlive => true;

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return RepaintBoundary(child: widget.child);
  }
}
