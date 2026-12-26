import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:nova_mobile/screens/edit_mode_screen.dart';
import 'package:nova_mobile/screens/main_shell.dart';
import 'package:nova_mobile/screens/masuk_screen.dart';
import 'package:nova_mobile/screens/proposal_review_screen.dart';
import 'package:nova_mobile/screens/voice_assistant_screen.dart';
import 'package:nova_mobile/services/briefing_service.dart';
import 'package:nova_mobile/state/nova_controller.dart';
import 'package:nova_mobile/theme/nova_theme.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  test('membacakan agenda sebelum status laptop yang terputus', () {
    final text = agendaSpeech(['Rapat pukul 09.00'], false, 2);
    expect(text.indexOf('Rapat'), lessThan(text.indexOf('Laptop')));
    expect(text, contains('mungkin sedang mati'));
    expect(text, contains('2 perintah'));
  });

  test('menyampaikan agenda kosong dan laptop yang terhubung', () {
    expect(
      agendaSpeech([], true, 0),
      startsWith('Belum ada tugas tersimpan. Laptop terhubung.'),
    );
  });

  test('isRemoteDesktopCommand mengenali perintah kontrol Windows PC', () {
    expect(NovaController.isRemoteDesktopCommand('Buka Notepad di laptop'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('Buka WhatsApp'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('Cek status laptop'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('Tolong gulir ke bawah'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('Tampilkan kalender di Windows'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('Lihat layar sekarang'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('Halo, apa kabar hari ini?'), isFalse);
  });

  test('normalizeSpokenTranscript memperbaiki salah dengar CCT menjadi CapCut', () {
    expect(NovaController.normalizeSpokenTranscript('buka CCT'), 'buka CapCut');
    expect(NovaController.normalizeSpokenTranscript('Buka cat Cut di laptop'), 'Buka CapCut di laptop');
    expect(NovaController.normalizeSpokenTranscript('buka CCPD'), 'buka ChatGPT');
    expect(NovaController.normalizeSpokenTranscript('cek kamera cctv'), 'cek kamera cctv');
    expect(NovaController.normalizeSpokenTranscript('buka cap card'), 'buka CapCut');
  });

  test('isVoiceInterruptMatch mencegah self-interrupt namun menerima perintah sela', () {
    expect(
      NovaController.isVoiceInterruptMatch('Nova stop', spokenText: 'berhenti sebentar'),
      isTrue,
    );
    expect(
      NovaController.isVoiceInterruptMatch('berhenti', spokenText: 'Saya akan berhenti sebentar'),
      isFalse,
    );
    expect(
      NovaController.isVoiceInterruptMatch('sebentar', spokenText: 'Halo Alvin'),
      isFalse,
    );
    expect(
      NovaController.isVoiceInterruptMatch('diam', spokenText: 'Notepad sudah kubuka'),
      isTrue,
    );
  });

  test('BriefingService tidak lagi memakai feed Antara News yang gagal TLS', () {
    expect(
      BriefingService.feeds.any((f) => f.url.contains('antaranews.com')),
      isFalse,
    );
    expect(
      BriefingService.feeds.any((f) => f.url.contains('republika.co.id')),
      isTrue,
    );
  });

  testWidgets('render MasukScreen Figma Liquid Glass tanpa overflow', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(390, 840);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    await tester.pumpWidget(
      MaterialApp(
        home: MasukScreen(
          palette: NovaPalette.resolve(isDark: true),
          onSignedInOverride: () {},
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 200));

    expect(find.text('NOVA'), findsOneWidget);
    expect(find.text('nova'), findsOneWidget);
    expect(find.text('Lanjutkan dengan Google'), findsOneWidget);
    expect(find.textContaining('Hari lebih'), findsOneWidget);
  });

  testWidgets(
    'navigasi tab bouncy, slider Efek kaca, tema Terang, dan Voice/Mode screen',
    (tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);

      SharedPreferences.setMockInitialValues({});
      final NovaController ctrl = NovaController(supabaseConfigured: false);
      await ctrl.initPreferences();
      addTearDown(ctrl.dispose);

      await tester.pumpWidget(MaterialApp(home: MainShell(controller: ctrl)));
      await tester.pump(const Duration(milliseconds: 300));

      // Beranda
      expect(find.text('Bicara ke Nova'), findsOneWidget);
      expect(find.text('Perlu perhatian'), findsOneWidget);

      Future<void> pumpFrames([int count = 12]) async {
        for (int i = 0; i < count; i++) {
          await tester.pump(const Duration(milliseconds: 50));
        }
      }

      // Pindah tab Tugas
      await tester.tap(find.text('Tugas'));
      await pumpFrames();
      expect(find.text('Tugas Nova'), findsOneWidget);

      // Pindah tab Mode
      await tester.tap(find.text('Mode'));
      await pumpFrames();
      expect(find.text('Mode saya'), findsOneWidget);
      expect(find.text('Buat mode baru'), findsOneWidget);

      // Pindah tab Pengaturan -> ubah efek kaca, ukuran Nova Pill, & tema Terang
      await tester.tap(find.text('Pengaturan'));
      await pumpFrames();
      expect(find.text('Akun & koneksi'), findsOneWidget);
      expect(find.text('Batas penggunaan'), findsOneWidget);

      final settingsList = find.byType(ListView).last;
      await tester.drag(settingsList, const Offset(0, -180));
      await pumpFrames(6);
      await tester.tap(find.text('Tampilan'));
      await pumpFrames(6);
      expect(ctrl.darkMode, isFalse);

      await tester.drag(settingsList, const Offset(0, -160));
      await pumpFrames(6);
      await tester.tap(find.text('Bold'));
      await pumpFrames(6);
      expect(ctrl.glassEffect, NovaGlassEffect.bold);

      await tester.drag(settingsList, const Offset(0, -350));
      await pumpFrames(6);
      expect(find.text('Nova Pill'), findsOneWidget);
      await tester.drag(settingsList, const Offset(0, -680));
      await pumpFrames(6);

      await tester.tap(find.text('Besar'));
      await pumpFrames(6);
      expect(ctrl.pillSize, NovaPillSize.besar);

      // Kembali ke Beranda dalam tema Terang (09 · Beranda terang)
      await tester.tap(find.text('Beranda'));
      await pumpFrames();
      expect(find.text('Bicara ke Nova'), findsOneWidget);

      // Render sub-screens (Asisten suara, Tinjau usulan, Edit mode)
      await tester.pumpWidget(
        MaterialApp(home: VoiceAssistantScreen(controller: ctrl)),
      );
      await tester.pump(const Duration(milliseconds: 200));
      expect(find.text('Transkrip Langsung'), findsOneWidget);

      await tester.pumpWidget(
        MaterialApp(
          home: ProposalReviewScreen(
            controller: ctrl,
            item: const NovaAttentionItem(
              id: 'demo-1',
              title: 'Tambahkan tenggat Algoritma?',
              subtitle: 'WhatsApp · Kelas IF-A',
              origin: 'WhatsApp',
              iconKey: 'calendar',
              sourceTable: 'approvals',
              isProposal: true,
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 200));
      expect(find.text('Setujui & tambahkan'), findsOneWidget);

      await tester.pumpWidget(
        MaterialApp(
          home: EditModeScreen(controller: ctrl, mode: ctrl.activeMode),
        ),
      );
      await tester.pump(const Duration(milliseconds: 200));
      expect(find.text('Simpan perubahan'), findsOneWidget);
    },
  );

  test('normalizeSpokenTranscript dan isRemoteDesktopCommand dukung varian tutup/blender', () {
    expect(NovaController.normalizeSpokenTranscript('Tutup blander 3d'), 'Tutup Blender 3d');
    expect(NovaController.normalizeSpokenTranscript('Buka CCT ini'), 'Buka CapCut ini');
    expect(NovaController.isRemoteDesktopCommand('Tutup aplikasi blender 3D ini'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('tutupin blender 3d'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('matikan blander'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('keluar dari capcut'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('hentikan blender'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('blender 3d tolong ditutup dong'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('aplikasi chrome nya mau saya tutup'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('saya pengen buka capcut'), isTrue);
    expect(NovaController.isRemoteDesktopCommand('jangan tutup blender'), isFalse);
    expect(NovaController.isRemoteDesktopCommand('cara nutup blender gimana?'), isFalse);
  });
}
