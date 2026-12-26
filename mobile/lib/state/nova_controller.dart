import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:uuid/uuid.dart';

import '../services/briefing_service.dart';
import '../services/tts_service.dart';
import '../theme/nova_theme.dart';
import '../widgets/liquid_glass.dart';

/// Builds natural Indonesian spoken summary of open agenda & laptop connection status.
String agendaSpeech(List<String> tasks, bool online, int waiting) {
  final String agenda = tasks.isEmpty
      ? 'Belum ada tugas tersimpan.'
      : 'Agenda tersimpan. ${tasks.join('. ')}.';
  final String status = online
      ? 'Laptop terhubung.'
      : 'Laptop tidak terhubung, mungkin sedang mati.';
  return '$agenda $status Ada $waiting perintah menunggu.';
}

class NovaAttentionItem {
  const NovaAttentionItem({
    required this.id,
    required this.title,
    required this.subtitle,
    required this.origin,
    required this.iconKey,
    required this.sourceTable,
    required this.isProposal,
    this.headline = 'Tambahkan ke Google Kalender?',
    this.cardCategoryLabel = 'Acara Baru',
    this.detailTitle = '',
    this.dateTimeLabel = '',
    this.reminderLabel = '',
    this.sourceSender = '',
    this.sourceQuote = '',
    this.rawId,
  });

  final String id;
  final String title;
  final String subtitle;
  final String origin;
  final String iconKey;
  final String
  sourceTable; // 'approvals' | 'nova_commands' | 'tasks' | 'nova_tasks'
  final bool isProposal;
  final String headline;
  final String cardCategoryLabel;
  final String detailTitle;
  final String dateTimeLabel;
  final String reminderLabel;
  final String sourceSender;
  final String sourceQuote;
  final String? rawId;
}

class NovaRunningItem {
  const NovaRunningItem({
    required this.id,
    required this.title,
    required this.subtitle,
    required this.progress,
    required this.iconKey,
    this.sourceTable = 'jobs',
  });

  final String id;
  final String title;
  final String subtitle;
  final double progress;
  final String iconKey;
  final String sourceTable;
}

class NovaCompletedItem {
  const NovaCompletedItem({
    required this.id,
    required this.title,
    required this.subtitle,
    required this.sourceTable,
  });

  final String id;
  final String title;
  final String subtitle;
  final String sourceTable;
}

class NovaModeItem {
  const NovaModeItem({
    required this.id,
    required this.name,
    required this.theme,
    required this.dnd,
    required this.playlistLabel,
    required this.isActive,
    required this.readResponses,
    this.persisted = false,
  });

  final String id;
  final String name;
  final String theme; // 'dark' | 'light'
  final bool dnd;
  final String playlistLabel;
  final bool isActive;
  final bool readResponses;
  final bool persisted;

  NovaModeItem copyWith({
    String? id,
    String? name,
    String? theme,
    bool? dnd,
    String? playlistLabel,
    bool? isActive,
    bool? readResponses,
    bool? persisted,
  }) {
    return NovaModeItem(
      id: id ?? this.id,
      name: name ?? this.name,
      theme: theme ?? this.theme,
      dnd: dnd ?? this.dnd,
      playlistLabel: playlistLabel ?? this.playlistLabel,
      isActive: isActive ?? this.isActive,
      readResponses: readResponses ?? this.readResponses,
      persisted: persisted ?? this.persisted,
    );
  }
}

class NovaBriefingItem {
  const NovaBriefingItem({
    required this.id,
    required this.title,
    required this.subtitle,
    required this.body,
    required this.timeLabel,
  });

  final String id;
  final String title;
  final String subtitle;
  final String body;
  final String timeLabel;
}

class NovaController extends ChangeNotifier {
  NovaController({required this.supabaseConfigured});

  final bool supabaseConfigured;
  NovaSpeechService? _speechInstance;
  NovaSpeechService get _speech => _speechInstance ??= NovaSpeechService();
  final Uuid _uuid = const Uuid();
  final BriefingService _briefingService = BriefingService();
  final MethodChannel _voiceChannel = const MethodChannel('nova/voice');
  final MethodChannel _systemChannel = const MethodChannel('nova/system');
  final ValueNotifier<double> voiceLevel = ValueNotifier<double>(0.0);
  bool _voiceChannelBound = false;
  bool _systemChannelBound = false;
  bool _overlayGranted = false;
  bool _storageGranted = false;
  bool _micGranted = false;
  bool _notifGranted = false;
  VoidCallback? onSystemOpenVoice;

  bool _darkMode = true;
  NovaGlassEffect _glassEffect = NovaGlassEffect.medium;
  bool _pillEnabled = true;
  NovaPillSize _pillSize = NovaPillSize.sedang;
  bool _pillAutoShrink = false;
  String _pillPosition = 'Atas tengah · bisa diseret';
  NovaPillVisualState _pillState = NovaPillVisualState.idle;
  String _pillAnswerText = '';
  int _pillAnswerSeconds = 6;
  String _notificationPref = 'Hanya yang penting';
  String _voiceLanguagePref = 'Otomatis · Indonesia / Inggris';
  String _voiceProfileId = NovaSpeechService.defaultVoiceId;
  NovaSpeechRate _speechRate = NovaSpeechRate.normal;
  String _voicePreviewLang = 'id';
  String _previewingVoiceId = '';
  String _lastTtsProvider = '';
  String _lastTtsError = '';
  Map<String, dynamic> _usageStats = <String, dynamic>{};

  static const Map<String, ({String label, String unit, double? limit, int resetHours, String note})>
  quotaMeta = {
    'gemini_live': (
      label: 'Gemini Live (WebRTC)',
      unit: 'sesi',
      limit: 10,
      resetHours: 24,
      note: 'Kuota harian akun Google; saat 429 otomatis beralih ke Live Gratis.',
    ),
    'gemini_flash': (
      label: 'Gemini 2.5 Flash (Cadangan & Vision)',
      unit: 'req',
      limit: 250,
      resetHours: 24,
      note: 'Batas referensi free tier per 24 jam.',
    ),
    'deepseek': (
      label: 'DeepSeek Chat (Utama · ai-proxy)',
      unit: 'req',
      limit: 500,
      resetHours: 24 * 30,
      note: 'Batas referensi lokal per 30 hari (anggaran USD dikelola di Desktop).',
    ),
    'free_local': (
      label: 'Live Gratis & Lokal (STT · Edge TTS)',
      unit: 'panggilan',
      limit: null,
      resetHours: 24,
      note: 'Gratis tanpa batas kuota (statistik direset tiap 24 jam).',
    ),
    'groq': (
      label: 'Groq Free Tier (Opsional)',
      unit: 'req',
      limit: 100,
      resetHours: 24,
      note: 'Referensi: 10 RPM / 100 RPD; Whisper 30 mnt/jam & 2 jam/hari.',
    ),
  };

  bool _desktopOnline = false;
  bool _loading = false;
  bool _loaded = false;
  bool _voiceListening = false;
  String _voiceTranscript = '“Nova, ringkas pesan penting hari ini.”';
  String _voiceReply = '';
  String _displayName = 'Alvin';
  String _userEmail = '';
  String? _statusMessage;

  List<NovaAttentionItem> _attentionItems = [];
  List<NovaAttentionItem> _proposals = [];
  List<NovaRunningItem> _runningItems = [];
  List<NovaCompletedItem> _completedItems = [];
  List<NovaModeItem> _modes = _defaultStarterModes();
  NovaBriefingItem _briefing = const NovaBriefingItem(
    id: 'default',
    title: 'Ringkasan pagi hari ini',
    subtitle: 'Siap dibacakan kapan saja',
    body:
        'Belum ada ringkasan briefing terbaru dari server. Ketuk untuk meminta Nova merangkum agenda & pesanmu hari ini.',
    timeLabel: '07.00 WIB',
  );

  Timer? _pollTimer;
  Timer? _pillAnswerTimer;
  Timer? _pillErrorTimer;
  bool _disposed = false;
  bool _briefingLoading = false;
  DateTime? _briefingUpdatedAt;
  DateTime? _lastBriefingAttempt;
  String _briefingError = '';
  String _lastRefreshSignature = '';

  bool get darkMode => _darkMode;
  NovaGlassEffect get glassEffect => _glassEffect;
  NovaPalette get palette =>
      NovaPalette.resolve(isDark: _darkMode, glassEffect: _glassEffect);
  bool get pillEnabled => _pillEnabled;
  bool get overlayGranted => _overlayGranted;
  bool get storageGranted => _storageGranted;
  bool get micGranted => _micGranted;
  bool get notifGranted => _notifGranted;
  bool get hasCoreMobilePermissions =>
      _overlayGranted && _storageGranted && _micGranted;
  NovaPillSize get pillSize => _pillSize;
  bool get pillAutoShrink => _pillAutoShrink;
  String get pillPosition => _pillPosition;
  NovaPillVisualState get pillState => _pillState;
  String get pillAnswerText => _pillAnswerText;
  int get pillAnswerSeconds => _pillAnswerSeconds;
  bool get briefingLoading => _briefingLoading;
  String get briefingError => _briefingError;
  bool get briefingStale {
    if (_briefing.id == 'default') return true;
    final at = _briefingUpdatedAt;
    if (at == null) return true;
    return DateTime.now().difference(at) > const Duration(minutes: 15);
  }

  int _voiceTurnSeq = 0;

  String get notificationPref => _notificationPref;
  String get voiceLanguagePref => _voiceLanguagePref;
  String get voiceProfileId => _voiceProfileId;
  NovaVoiceProfile get activeVoiceProfile =>
      findNovaVoiceProfile(_voiceProfileId);
  NovaSpeechRate get speechRate => _speechRate;
  String get voicePreviewLang => _voicePreviewLang;
  String get voiceLanguageMode => resolveLanguageMode(_voiceLanguagePref);
  String get previewingVoiceId => _previewingVoiceId;
  String get lastTtsProvider => _lastTtsProvider;
  String get lastTtsError => _lastTtsError;

  bool get desktopOnline => _desktopOnline;
  bool get loading => _loading;
  bool get loaded => _loaded;
  bool get voiceListening => _voiceListening;
  String get voiceTranscript => _voiceTranscript;
  String get voiceReply => _voiceReply;
  String get displayName => _displayName;
  String get userEmail => _userEmail;
  String? get statusMessage => _statusMessage;

  List<NovaAttentionItem> get attentionItems => _attentionItems;
  List<NovaAttentionItem> get proposals => _proposals;
  List<NovaRunningItem> get runningItems => _runningItems;
  List<NovaCompletedItem> get completedItems => _completedItems;
  List<NovaModeItem> get modes => _modes;
  NovaBriefingItem get briefing => _briefing;

  NovaModeItem get activeMode =>
      _modes.firstWhere((m) => m.isActive, orElse: () => _modes.first);

  static List<NovaModeItem> _defaultStarterModes() => const [
    NovaModeItem(
      id: 'starter-fokus',
      name: 'Fokus belajar',
      theme: 'dark',
      dnd: true,
      playlistLabel: 'Fokus malam',
      isActive: true,
      readResponses: false,
    ),
    NovaModeItem(
      id: 'starter-kerja',
      name: 'Kerja',
      theme: 'dark',
      dnd: false,
      playlistLabel: 'Playlist Kerja',
      isActive: false,
      readResponses: true,
    ),
    NovaModeItem(
      id: 'starter-santai',
      name: 'Santai',
      theme: 'light',
      dnd: false,
      playlistLabel: 'Playlist Santai',
      isActive: false,
      readResponses: true,
    ),
  ];

  Future<void> initPreferences() async {
    final prefs = await SharedPreferences.getInstance();
    _darkMode = prefs.getBool('novaDarkMode') ?? true;
    _glassEffect = NovaGlassEffect.fromName(
      prefs.getString('novaGlassEffect') ?? 'Medium',
    );
    _pillEnabled = prefs.getBool('novaPillEnabled') ?? true;
    _pillSize = NovaPillSize.fromName(
      prefs.getString('novaPillSize') ?? 'Sedang',
    );
    _pillAutoShrink = prefs.getBool('novaPillAutoShrink') ?? false;
    _pillPosition =
        prefs.getString('novaPillPosition') ?? 'Atas tengah · bisa diseret';
    _notificationPref =
        prefs.getString('novaNotificationPref') ?? 'Hanya yang penting';
    _voiceLanguagePref =
        prefs.getString('novaVoiceLanguage') ??
        'Otomatis · Indonesia / Inggris';
    _voiceProfileId =
        prefs.getString('novaVoiceProfileId') ??
        NovaSpeechService.defaultVoiceId;
    _speechRate = NovaSpeechRate.fromName(
      prefs.getString('novaSpeechRate') ?? 'Normal',
    );
    _loadCachedBriefing(prefs);
    _loadUsageStats(prefs);
    _bindVoiceChannel();
    _bindSystemChannel();
    unawaited(refreshSystemPermissions());
    notifyListeners();
  }

  void _loadUsageStats(SharedPreferences prefs) {
    final String raw = prefs.getString('novaUsageStatsJson') ?? '';
    if (raw.isNotEmpty) {
      try {
        final decoded = jsonDecode(raw);
        if (decoded is Map<String, dynamic>) {
          _usageStats = decoded;
        }
      } catch (_) {}
    }
    _rollUsageWindows();
  }

  bool _rollUsageWindows() {
    final DateTime now = DateTime.now().toUtc();
    bool changed = false;
    quotaMeta.forEach((key, meta) {
      final dynamic existing = _usageStats[key];
      DateTime? resetAt;
      if (existing is Map) {
        resetAt = DateTime.tryParse((existing['reset_at'] ?? '').toString());
      }
      if (existing is! Map || resetAt == null || !now.isBefore(resetAt)) {
        _usageStats[key] = <String, dynamic>{
          'used': 0,
          'rate_limited': false,
          'reset_at': now.add(Duration(hours: meta.resetHours)).toIso8601String(),
        };
        changed = true;
      }
    });
    if (changed) {
      _savePrefString('novaUsageStatsJson', jsonEncode(_usageStats));
    }
    return changed;
  }

  void recordUsage(String providerKey, {int count = 1, bool rateLimited = false}) {
    if (!quotaMeta.containsKey(providerKey)) return;
    _rollUsageWindows();
    final Map<String, dynamic> bucket = Map<String, dynamic>.from(
      (_usageStats[providerKey] as Map?) ?? <String, dynamic>{},
    );
    bucket['used'] = ((bucket['used'] as num?)?.toInt() ?? 0) + count;
    if (rateLimited) bucket['rate_limited'] = true;
    _usageStats[providerKey] = bucket;
    _savePrefString('novaUsageStatsJson', jsonEncode(_usageStats));
    if (!_disposed) notifyListeners();
  }

  Future<void> resetUsageCounters() async {
    final DateTime now = DateTime.now().toUtc();
    _usageStats = {
      for (final entry in quotaMeta.entries)
        entry.key: <String, dynamic>{
          'used': 0,
          'rate_limited': false,
          'reset_at': now
              .add(Duration(hours: entry.value.resetHours))
              .toIso8601String(),
        },
    };
    await _savePrefString('novaUsageStatsJson', jsonEncode(_usageStats));
    if (!_disposed) notifyListeners();
  }

  static String formatResetCountdown(DateTime resetAt, DateTime now) {
    final int secs = resetAt.difference(now).inSeconds.clamp(0, 99999999);
    final int days = secs ~/ 86400;
    final int hours = (secs % 86400) ~/ 3600;
    final int mins = (secs % 3600) ~/ 60;
    if (days > 0) return '$days hari $hours jam';
    if (hours > 0) return '$hours jam $mins mnt';
    return '${mins < 1 ? 1 : mins} mnt';
  }

  List<Map<String, dynamic>> get usageSnapshot {
    _rollUsageWindows();
    final DateTime now = DateTime.now().toUtc();
    return quotaMeta.entries.map((entry) {
      final meta = entry.value;
      final Map<dynamic, dynamic> bucket =
          (_usageStats[entry.key] as Map?) ?? const {};
      final int used = (bucket['used'] as num?)?.toInt() ?? 0;
      final bool limited = bucket['rate_limited'] == true;
      final DateTime resetAt =
          DateTime.tryParse((bucket['reset_at'] ?? '').toString()) ??
          now.add(Duration(hours: meta.resetHours));
      final double? lim = meta.limit;
      final String usedDisplay = lim == null
          ? '$used panggilan hari ini'
          : '$used / ${lim.toInt()} ${meta.unit}';
      final String remainingDisplay = lim == null
          ? 'Tanpa batas (Gratis)'
          : limited
          ? 'Terkena batas 429'
          : 'Sisa ${(lim.toInt() - used).clamp(0, lim.toInt())} ${meta.unit}';
      final double ratio = lim == null || lim <= 0
          ? 0.0
          : (used / lim).clamp(0.0, 1.0);
      final String resetEvery = meta.resetHours >= 24 * 30
          ? 'Tiap 30 hari'
          : 'Tiap ${meta.resetHours} jam';
      return <String, dynamic>{
        'key': entry.key,
        'label': meta.label,
        'used_display': usedDisplay,
        'remaining_display': remainingDisplay,
        'ratio': ratio,
        'rate_limited': limited,
        'reset_every': resetEvery,
        'reset_in': formatResetCountdown(resetAt, now),
        'note': meta.note,
      };
    }).toList();
  }

  void _loadCachedBriefing(SharedPreferences prefs) {
    final String cachedBody = (prefs.getString('novaBriefingBody') ?? '')
        .trim();
    if (cachedBody.isEmpty) return;
    final DateTime? at = DateTime.tryParse(
      prefs.getString('novaBriefingAt') ?? '',
    );
    _briefingUpdatedAt = at;
    _briefing = NovaBriefingItem(
      id: prefs.getString('novaBriefingId') ?? 'cached',
      title: prefs.getString('novaBriefingTitle') ?? 'Briefing harian',
      subtitle:
          prefs.getString('novaBriefingSubtitle') ?? 'Ringkasan berita terkini',
      body: cachedBody,
      timeLabel: prefs.getString('novaBriefingTime') ?? _timeLabel(at),
    );
  }

  void _bindVoiceChannel() {
    if (_voiceChannelBound) return;
    _voiceChannelBound = true;
    _voiceChannel.setMethodCallHandler((call) async {
      if (call.method == 'rms') {
        final dynamic raw = call.arguments;
        if (raw is num && !_disposed) {
          voiceLevel.value = raw.toDouble().clamp(0.0, 1.0);
        }
      }
      return null;
    });
  }

  void _bindSystemChannel() {
    if (_systemChannelBound) return;
    _systemChannelBound = true;
    _systemChannel.setMethodCallHandler((call) async {
      if (call.method == 'openVoice') {
        onSystemOpenVoice?.call();
      } else if (call.method == 'permissionsChanged' && call.arguments is Map) {
        _applyPermissionMap(call.arguments as Map);
      }
      return null;
    });
  }

  void _applyPermissionMap(Map<dynamic, dynamic> map) {
    _overlayGranted = map['overlay'] == true;
    _storageGranted = map['storage'] == true;
    _micGranted = map['mic'] == true;
    _notifGranted = map['notifications'] == true;
    if (!_disposed) notifyListeners();
  }

  Future<void> refreshSystemPermissions() async {
    try {
      final res = await _systemChannel.invokeMethod<dynamic>('checkPermissions');
      if (res is Map) {
        _applyPermissionMap(res);
      }
      await syncSystemOverlayPill();
    } catch (_) {
      // Non-Android / widget tests do not implement `nova/system`.
    }
  }

  Future<void> requestOverlayPermission() async {
    try {
      await _systemChannel.invokeMethod<dynamic>('requestOverlayPermission');
    } catch (_) {}
  }

  Future<void> openAppInfoSettings() async {
    try {
      await _systemChannel.invokeMethod<dynamic>('openAppInfoSettings');
    } catch (_) {}
  }

  Future<void> requestStoragePermission() async {
    try {
      await _systemChannel.invokeMethod<dynamic>('requestStoragePermission');
      await refreshSystemPermissions();
    } catch (_) {}
  }

  Future<void> requestMicPermission() async {
    try {
      await _systemChannel.invokeMethod<dynamic>('requestMicPermission');
      await refreshSystemPermissions();
    } catch (_) {}
  }

  Future<bool> launchPhoneApp(String name) async {
    try {
      return await _systemChannel.invokeMethod<bool>('launchPhoneApp', name) ==
          true;
    } catch (_) {
      return false;
    }
  }

  Future<void> syncSystemOverlayPill() async {
    try {
      await _systemChannel.invokeMethod<dynamic>(
        'setOverlayPillEnabled',
        _pillEnabled && _overlayGranted,
      );
    } catch (_) {}
  }

  Future<void> showSystemOverlayPillNow() async {
    try {
      await _systemChannel.invokeMethod<dynamic>('showOverlayPillNow');
    } catch (_) {}
  }

  Future<void> _savePrefBool(String k, bool v) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(k, v);
  }

  Future<void> _savePrefString(String k, String v) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(k, v);
  }

  void setDarkMode(bool dark) {
    _darkMode = dark;
    _savePrefBool('novaDarkMode', dark);
    notifyListeners();
  }

  void setGlassEffect(NovaGlassEffect effect) {
    _glassEffect = effect;
    _savePrefString('novaGlassEffect', effect.label);
    notifyListeners();
  }

  void setPillEnabled(bool enabled) {
    _pillEnabled = enabled;
    if (!enabled) {
      _pillState = NovaPillVisualState.idle;
    }
    _savePrefBool('novaPillEnabled', enabled);
    unawaited(syncSystemOverlayPill());
    notifyListeners();
  }

  void setPillSize(NovaPillSize size) {
    _pillSize = size;
    _savePrefString('novaPillSize', size.label);
    notifyListeners();
  }

  void setPillAutoShrink(bool shrink) {
    _pillAutoShrink = shrink;
    _savePrefBool('novaPillAutoShrink', shrink);
    notifyListeners();
  }

  void setPillPosition(String pos) {
    _pillPosition = pos;
    _savePrefString('novaPillPosition', pos);
    notifyListeners();
  }

  void setPillState(NovaPillVisualState state) {
    if (_disposed) return;
    if (_pillState != state) _pillState = state;
    if (state != NovaPillVisualState.answer &&
        state != NovaPillVisualState.error) {
      _pillAnswerText = '';
    }
    if (state != NovaPillVisualState.listening) {
      voiceLevel.value = 0;
    }
    notifyListeners();
  }

  void _cancelPillTimers() {
    _pillAnswerTimer?.cancel();
    _pillAnswerTimer = null;
    _pillErrorTimer?.cancel();
    _pillErrorTimer = null;
  }

  void _showPillError(String message) {
    _voiceReply = message;
    _pillAnswerText = message;
    _pillState = NovaPillVisualState.error;
    notifyListeners();
    _pillErrorTimer?.cancel();
    _pillErrorTimer = Timer(const Duration(seconds: 3), () {
      if (_disposed) return;
      if (_pillState == NovaPillVisualState.error) {
        _pillState = NovaPillVisualState.idle;
        _pillAnswerText = '';
        notifyListeners();
      }
    });
  }

  void setNotificationPref(String value) {
    _notificationPref = value;
    _savePrefString('novaNotificationPref', value);
    notifyListeners();
  }

  void setVoiceLanguagePref(String value) {
    _voiceLanguagePref = value;
    _savePrefString('novaVoiceLanguage', value);
    notifyListeners();
  }

  void setVoiceProfileId(String id) {
    final NovaVoiceProfile profile = findNovaVoiceProfile(id);
    _voiceProfileId = profile.id;
    _savePrefString('novaVoiceProfileId', profile.id);
    notifyListeners();
  }

  void setSpeechRate(NovaSpeechRate rate) {
    _speechRate = rate;
    _savePrefString('novaSpeechRate', rate.label);
    notifyListeners();
  }

  void setVoicePreviewLang(String lang) {
    _voicePreviewLang = lang == 'en' ? 'en' : 'id';
    notifyListeners();
  }

  Future<void> stopSpeech() async {
    _previewingVoiceId = '';
    if (_speechInstance != null) {
      await _speechInstance!.stop();
    }
    if (!_disposed) notifyListeners();
  }

  Future<void> previewVoice(NovaVoiceProfile profile, {String? lang}) async {
    if (_disposed) return;
    final String effectiveLang =
        (lang ?? _voicePreviewLang) == 'en' ? 'en' : 'id';
    if (_previewingVoiceId == profile.id) {
      await stopSpeech();
      return;
    }
    _previewingVoiceId = profile.id;
    _lastTtsError = '';
    notifyListeners();
    try {
      final String provider = await _speech.speak(
        profile.sampleFor(effectiveLang),
        db: _client,
        preferEnglish: effectiveLang == 'en',
        languageMode: effectiveLang,
        profile: profile,
        speed: _speechRate,
      );
      _lastTtsProvider = provider;
      _lastTtsError = _speech.lastError;
    } catch (err) {
      _lastTtsError = '$err';
    } finally {
      if (!_disposed && _previewingVoiceId == profile.id) {
        _previewingVoiceId = '';
        notifyListeners();
      }
    }
  }

  RealtimeChannel? _jobsRtChannel;
  String? _jobsRtUid;
  bool _jobsRtSubscribed = false;
  Completer<bool>? _jobsRtReady;
  final Map<String, void Function(Map<String, dynamic>)> _pendingJobListeners =
      {};

  void startPolling() {
    _pollTimer?.cancel();
    final db = _client;
    final uid = db?.auth.currentUser?.id;
    if (db != null && uid != null && db.auth.currentSession != null) {
      unawaited(_ensureJobsRealtimeSubscribed(db, uid));
    }
    refreshAll();
    _pollTimer = Timer.periodic(
      const Duration(seconds: 12),
      (_) => refreshAll(),
    );
  }

  void stopPolling() {
    _pollTimer?.cancel();
    _pollTimer = null;
    _detachJobsRealtime();
  }

  void _detachJobsRealtime() {
    final ch = _jobsRtChannel;
    _jobsRtChannel = null;
    _jobsRtUid = null;
    _jobsRtSubscribed = false;
    final ready = _jobsRtReady;
    _jobsRtReady = null;
    if (ready != null && !ready.isCompleted) ready.complete(false);
    final db = _client;
    if (ch != null && db != null) {
      unawaited(db.removeChannel(ch));
    }
  }

  Future<bool> _ensureJobsRealtimeSubscribed(
    SupabaseClient db,
    String uid, {
    Duration waitTimeout = const Duration(milliseconds: 900),
  }) async {
    if (_disposed) return false;
    if (_jobsRtChannel != null && _jobsRtUid == uid && _jobsRtSubscribed) {
      return true;
    }
    if (_jobsRtChannel != null &&
        (_jobsRtUid != uid ||
            (_jobsRtReady != null && _jobsRtReady!.isCompleted && !_jobsRtSubscribed))) {
      _detachJobsRealtime();
    }
    if (_jobsRtChannel == null) {
      final Completer<bool> ready = Completer<bool>();
      _jobsRtReady = ready;
      _jobsRtUid = uid;
      _jobsRtSubscribed = false;
      final RealtimeChannel ch = db
          .channel('mobile-live-jobs-$uid')
          .onPostgresChanges(
            event: PostgresChangeEvent.update,
            schema: 'public',
            table: 'jobs',
            filter: PostgresChangeFilter(
              type: PostgresChangeFilterType.eq,
              column: 'user_id',
              value: uid,
            ),
            callback: (payload) {
              final row = Map<String, dynamic>.from(payload.newRecord);
              if (row['user_id'] != uid) return;
              final String id = (row['id'] ?? '').toString();
              final listener = _pendingJobListeners[id];
              if (listener != null) listener(row);
            },
          );
      _jobsRtChannel = ch;
      ch.subscribe((status, error) {
        if (!identical(_jobsRtChannel, ch)) return;
        if (status == RealtimeSubscribeStatus.subscribed) {
          _jobsRtSubscribed = true;
          if (!ready.isCompleted) ready.complete(true);
        } else if (status == RealtimeSubscribeStatus.channelError ||
            status == RealtimeSubscribeStatus.closed ||
            status == RealtimeSubscribeStatus.timedOut) {
          _jobsRtSubscribed = false;
          if (!ready.isCompleted) ready.complete(false);
        }
      });
    }
    final Completer<bool>? ready = _jobsRtReady;
    if (ready == null) return _jobsRtSubscribed;
    try {
      return await ready.future.timeout(waitTimeout, onTimeout: () => false);
    } catch (_) {
      return false;
    }
  }

  @override
  void dispose() {
    _disposed = true;
    stopPolling();
    _cancelPillTimers();
    if (_voiceChannelBound) {
      _voiceChannel.setMethodCallHandler(null);
      unawaited(_stopNativeSpeech());
    }
    if (_systemChannelBound) {
      _systemChannel.setMethodCallHandler(null);
    }
    voiceLevel.dispose();
    if (_speechInstance != null) unawaited(_speechInstance!.dispose());
    super.dispose();
  }

  Future<void> _stopNativeSpeech() async {
    try {
      await _voiceChannel.invokeMethod<void>('stop');
    } catch (_) {}
  }

  SupabaseClient? get _client =>
      supabaseConfigured ? Supabase.instance.client : null;

  void syncUserMetadata() {
    final user = _client?.auth.currentUser;
    if (user == null) return;
    final meta = user.userMetadata ?? const <String, dynamic>{};
    _userEmail = user.email ?? '';
    final rawName =
        (meta['full_name'] ??
                meta['name'] ??
                user.email?.split('@').first ??
                'Alvin')
            .toString()
            .trim();
    if (rawName.isNotEmpty) {
      _displayName = rawName.split(' ').first;
    }
  }

  Future<void> refreshAll({bool force = false}) async {
    final db = _client;
    if (db == null || db.auth.currentSession == null || _loading) return;
    _loading = true;
    syncUserMetadata();
    bool changed = force;
    try {
      final onlineFuture = db
          .rpc('nova_laptop_online')
          .then<bool>((v) => v == true)
          .catchError((_) => false);
      final approvalsFuture = db
          .from('approvals')
          .select()
          .eq('status', 'pending')
          .order('created_at', ascending: false)
          .limit(12)
          .then<List<dynamic>>((v) => v)
          .catchError((_) => <dynamic>[]);
      final cmdsFuture = db
          .from('nova_commands')
          .select()
          .inFilter('status', ['queued', 'confirm'])
          .order('created_at', ascending: false)
          .limit(20)
          .then<List<dynamic>>((v) => v)
          .catchError((_) => <dynamic>[]);
      final tasksFuture = db
          .from('tasks')
          .select()
          .order('created_at', ascending: false)
          .limit(25)
          .then<List<dynamic>>((v) => v)
          .catchError((_) => <dynamic>[]);
      final novaTasksFuture = db
          .from('nova_tasks')
          .select()
          .order('created_at', ascending: false)
          .limit(25)
          .then<List<dynamic>>((v) => v)
          .catchError((_) => <dynamic>[]);
      final jobsFuture = db
          .from('jobs')
          .select()
          .or('status.in.(queued,running),kind.eq.mobile_live_v1')
          .order('created_at', ascending: false)
          .limit(10)
          .then<List<dynamic>>((v) => v)
          .catchError((_) => <dynamic>[]);
      final modesFuture = db
          .from('modes')
          .select()
          .order('created_at')
          .limit(12)
          .then<List<dynamic>>((v) => v)
          .catchError((_) => <dynamic>[]);
      final summariesFuture = db
          .from('summaries')
          .select()
          .order('created_at', ascending: false)
          .limit(3)
          .then<List<dynamic>>((v) => v)
          .catchError((_) => <dynamic>[]);

      final results = await Future.wait<dynamic>([
        onlineFuture,
        approvalsFuture,
        cmdsFuture,
        tasksFuture,
        novaTasksFuture,
        jobsFuture,
        modesFuture,
        summariesFuture,
      ]);

      _desktopOnline = results[0] as bool;
      final approvalsRaw = results[1] as List<dynamic>;
      final cmdsRaw = results[2] as List<dynamic>;
      final tasksRaw = results[3] as List<dynamic>;
      final novaTasksRaw = results[4] as List<dynamic>;
      final jobsRaw = results[5] as List<dynamic>;
      final modesRaw = results[6] as List<dynamic>;
      final summariesRaw = results[7] as List<dynamic>;

      // Only rebuild the UI when the polled data actually differs; the 12s poll
      // otherwise rebuilt the whole shell & PageView every tick.
      final String signature = jsonEncode([
        results[0],
        approvalsRaw,
        cmdsRaw,
        tasksRaw,
        novaTasksRaw,
        jobsRaw,
        modesRaw,
        summariesRaw,
      ]);
      changed =
          changed ||
          !_loaded ||
          signature != _lastRefreshSignature ||
          _statusMessage != null;
      _lastRefreshSignature = signature;

      final List<NovaAttentionItem> proposals = [];
      for (final raw in approvalsRaw) {
        final m = Map<String, dynamic>.from(raw as Map);
        final payload = (m['payload'] is Map)
            ? Map<String, dynamic>.from(m['payload'] as Map)
            : <String, dynamic>{};
        final act = (m['action_type'] ?? 'action').toString();
        final icon = act.contains('calendar')
            ? 'calendar'
            : (act.contains('file') || act.contains('move'))
            ? 'folder'
            : act.contains('mail')
            ? 'mail'
            : 'chat';
        final title =
            (payload['title'] ??
                    payload['summary'] ??
                    (act == 'files_move'
                        ? 'Rapikan berkas di folder Desktop'
                        : 'Persetujuan aksi Nova'))
                .toString();
        proposals.add(
          NovaAttentionItem(
            id: m['id'].toString(),
            rawId: m['id'].toString(),
            title: title,
            subtitle: (payload['source'] ?? 'Usulan aksi · Perlu izinmu')
                .toString(),
            origin: (payload['origin'] ?? 'Nova').toString(),
            iconKey: icon,
            sourceTable: 'approvals',
            isProposal: true,
            headline: act.contains('calendar')
                ? 'Tambahkan ke Google Kalender?'
                : 'Jalankan tindakan di Desktop?',
            cardCategoryLabel: act.contains('calendar')
                ? 'Acara Baru'
                : 'Usulan Tindakan',
            detailTitle: title,
            dateTimeLabel:
                (payload['when'] ?? payload['time'] ?? 'Menunggu persetujuan')
                    .toString(),
            reminderLabel:
                (payload['reminder'] ??
                        'Nova belum menjalankan tindakan apa pun.')
                    .toString(),
            sourceSender: (payload['sender'] ?? 'Asisten Nova').toString(),
            sourceQuote: (payload['quote'] ?? payload['reason'] ?? title)
                .toString(),
          ),
        );
      }

      for (final raw in cmdsRaw) {
        final m = Map<String, dynamic>.from(raw as Map);
        final status = (m['status'] ?? 'queued').toString();
        final taskTitle = (m['task_title'] ?? '').toString();
        if (taskTitle.isEmpty) continue;
        proposals.add(
          NovaAttentionItem(
            id: m['id'].toString(),
            rawId: m['id'].toString(),
            title: taskTitle,
            subtitle: status == 'confirm'
                ? 'Perlu konfirmasi untuk tetap dijalankan'
                : 'Antrean perintah menuju desktop',
            origin: 'Mobile',
            iconKey: status == 'confirm' ? 'calendar' : 'monitor',
            sourceTable: 'nova_commands',
            isProposal: status == 'confirm',
            headline: status == 'confirm'
                ? 'Tetap jalankan perintah ini?'
                : 'Antrean perintah Desktop',
            cardCategoryLabel: status == 'confirm'
                ? 'Konfirmasi Antrean'
                : 'Perintah Terjadwal',
            detailTitle: taskTitle,
            dateTimeLabel: m['execute_by'] != null
                ? _formatIso(m['execute_by'].toString())
                : 'Saat desktop terhubung',
            reminderLabel: 'Sinkronisasi real-time lewat Supabase',
            sourceSender: 'Nova Mobile',
            sourceQuote: taskTitle,
          ),
        );
      }

      final List<NovaAttentionItem> attention = [...proposals];
      final List<NovaRunningItem> running = [];
      final List<NovaCompletedItem> completed = [];

      for (final raw in jobsRaw) {
        final m = Map<String, dynamic>.from(raw as Map);
        final inp = (m['input'] is Map)
            ? Map<String, dynamic>.from(m['input'] as Map)
            : <String, dynamic>{};
        final st = (m['status'] ?? 'queued').toString();
        if (m['kind'] == 'mobile_live_v1' &&
            const ['done', 'failed', 'cancelled'].contains(st)) {
          final result = m['result'];
          completed.add(
            NovaCompletedItem(
              id: m['id'].toString(),
              title: inp['title']?.toString() ?? 'Nova Live',
              subtitle:
                  (m['error'] ?? (result is Map ? result['reply'] : null) ?? st)
                      .toString(),
              sourceTable: 'jobs',
            ),
          );
          continue;
        }
        running.add(
          NovaRunningItem(
            id: m['id'].toString(),
            title: (inp['title'] ?? inp['query'] ?? m['kind'] ?? 'Tugas AI')
                .toString(),
            subtitle: st == 'running' ? 'Sedang diproses' : 'Dalam antrean',
            progress: st == 'running' ? 0.60 : 0.22,
            iconKey: 'research',
            sourceTable: 'jobs',
          ),
        );
      }

      for (final raw in tasksRaw) {
        final m = Map<String, dynamic>.from(raw as Map);
        final st = (m['status'] ?? 'baru').toString();
        final origin = (m['origin'] ?? 'manual').toString();
        final icon = origin == 'gmail'
            ? 'mail'
            : (origin == 'discord' || origin == 'whatsapp')
            ? 'calendar'
            : 'folder';
        if (st == 'selesai') {
          completed.add(
            NovaCompletedItem(
              id: m['id'].toString(),
              title: (m['title'] ?? '').toString(),
              subtitle:
                  '${origin.toUpperCase()} · ${_formatIso(m['updated_at']?.toString() ?? '')}',
              sourceTable: 'tasks',
            ),
          );
        } else if (st == 'dikerjakan') {
          running.add(
            NovaRunningItem(
              id: m['id'].toString(),
              title: (m['title'] ?? '').toString(),
              subtitle: (m['origin_ref'] ?? 'Sedang dikerjakan').toString(),
              progress: 0.65,
              iconKey: icon,
              sourceTable: 'tasks',
            ),
          );
        } else if (st == 'baru') {
          attention.add(
            NovaAttentionItem(
              id: m['id'].toString(),
              rawId: m['id'].toString(),
              title: (m['title'] ?? '').toString(),
              subtitle:
                  '${origin.isEmpty ? 'Tugas' : _capitalize(origin)} · ${m['origin_ref'] ?? (m['deadline'] != null ? _formatIso(m['deadline'].toString()) : 'Aktif')}',
              origin: _capitalize(origin),
              iconKey: icon,
              sourceTable: 'tasks',
              isProposal: false,
              detailTitle: (m['title'] ?? '').toString(),
              dateTimeLabel: m['deadline'] != null
                  ? _formatIso(m['deadline'].toString())
                  : 'Tanpa tenggat',
              reminderLabel:
                  (m['detail'] ?? 'Tugas aktif dari riwayat sinkronisasi')
                      .toString(),
              sourceSender: _capitalize(origin),
              sourceQuote: (m['detail'] ?? m['title'] ?? '').toString(),
            ),
          );
        }
      }

      for (final raw in novaTasksRaw) {
        final m = Map<String, dynamic>.from(raw as Map);
        final done = m['completed'] == true;
        final title = (m['title'] ?? '').toString();
        if (title.isEmpty) continue;
        if (done) {
          completed.add(
            NovaCompletedItem(
              id: m['id'].toString(),
              title: title,
              subtitle: 'Selesai · Desktop',
              sourceTable: 'nova_tasks',
            ),
          );
        } else {
          attention.add(
            NovaAttentionItem(
              id: m['id'].toString(),
              rawId: m['id'].toString(),
              title: title,
              subtitle: m['due_at'] != null
                  ? 'Agenda · ${_formatIso(m['due_at'].toString())}'
                  : 'Agenda tersimpan',
              origin: 'Desktop',
              iconKey: 'calendar',
              sourceTable: 'nova_tasks',
              isProposal: false,
              detailTitle: title,
              dateTimeLabel: m['due_at'] != null
                  ? _formatIso(m['due_at'].toString())
                  : 'Agenda aktif',
              sourceSender: 'Desktop Nova',
              sourceQuote: title,
            ),
          );
        }
      }

      if (modesRaw.isNotEmpty) {
        _modes = modesRaw.map((raw) {
          final m = Map<String, dynamic>.from(raw as Map);
          return NovaModeItem(
            id: m['id'].toString(),
            name: (m['name'] ?? 'Mode').toString(),
            theme: (m['theme'] ?? 'dark').toString(),
            dnd: m['dnd'] == true,
            playlistLabel: (m['playlist_url']?.toString().isNotEmpty == true)
                ? m['playlist_url'].toString()
                : 'Fokus malam',
            isActive: m['is_active'] == true,
            readResponses: true,
            persisted: true,
          );
        }).toList();
      }

      if (summariesRaw.isNotEmpty) {
        Map<String, dynamic>? picked;
        for (final raw in summariesRaw) {
          final m = Map<String, dynamic>.from(raw as Map);
          if ((m['short_text'] ?? '').toString().trim().isNotEmpty) {
            picked = m;
            break;
          }
        }
        if (picked != null) {
          final txt = picked['short_text'].toString().trim();
          final String origin = (picked['origin'] ?? 'manual').toString();
          final DateTime? at = DateTime.tryParse(
            (picked['created_at'] ?? '').toString(),
          );
          _briefing = NovaBriefingItem(
            id: picked['id'].toString(),
            title: 'Briefing harian',
            subtitle: origin == 'manual'
                ? 'Ringkasan berita & agenda terkini'
                : 'Ringkasan ${_capitalize(origin)}',
            body: txt,
            timeLabel: _timeLabel(at),
          );
          _briefingUpdatedAt = at ?? _briefingUpdatedAt;
        }
      }

      _proposals = proposals;
      _attentionItems = attention;
      _runningItems = running;
      _completedItems = completed;
      _loaded = true;
      _statusMessage = null;

      // Sync pill notification when a genuine pending approval arrives!
      if (_pillEnabled &&
          _proposals.any((p) => p.isProposal) &&
          _pillState == NovaPillVisualState.idle) {
        _pillState = NovaPillVisualState.approval;
      }

      // Generate a fresh news briefing automatically when the stored one is old.
      if (briefingStale) {
        unawaited(ensureFreshBriefing());
      }
    } catch (_) {
      final String msg =
          'Data belum dapat diperbarui. Periksa koneksi ke Supabase.';
      if (_statusMessage != msg) changed = true;
      _statusMessage = msg;
    } finally {
      _loading = false;
      if (changed && !_disposed) notifyListeners();
    }
  }

  /// Generates a fresh, internet-sourced daily briefing when the stored one is
  /// missing or older than 90 minutes. Throttled so failed attempts do not hammer
  /// the AI proxy on every poll tick.
  Future<void> ensureFreshBriefing() async {
    final db = _client;
    if (_disposed || db == null || db.auth.currentSession == null) return;
    if (_briefingLoading || !briefingStale) return;
    final DateTime? last = _lastBriefingAttempt;
    if (last != null &&
        _briefingError.isNotEmpty &&
        DateTime.now().difference(last) < const Duration(minutes: 3)) {
      return;
    }
    await generateBriefing();
  }

  /// Fetches live headlines from free Indonesian RSS feeds and asks Gemini
  /// (through Supabase `ai-proxy`, so keys stay server-side) to write the
  /// briefing. Falls back to a live headline digest if AI is unavailable.
  Future<void> generateBriefing() async {
    final db = _client;
    if (_disposed || _briefingLoading) return;
    if (db == null || db.auth.currentSession == null) {
      _briefingError =
          'Masuk dengan Google agar Nova bisa mengambil berita terkini.';
      notifyListeners();
      return;
    }
    _briefingLoading = true;
    _briefingError = '';
    _lastBriefingAttempt = DateTime.now();
    notifyListeners();
    try {
      final DailyBriefingResult result = await _briefingService.generate(
        db: db,
        userDisplayName: _displayName,
      );
      if (_disposed) return;
      final DateTime now = result.generatedAt;
      _briefing = NovaBriefingItem(
        id: 'live-${now.millisecondsSinceEpoch}',
        title: result.title,
        subtitle: result.usedAi
            ? 'Ringkasan AI · ${result.headlines.length} berita terkini'
            : 'Ringkasan berita terkini · ${result.headlines.length} sumber',
        body: result.body,
        timeLabel: _timeLabel(now),
      );
      _briefingUpdatedAt = now;
      _briefingError = '';
      await _cacheBriefing(now);
      // Simpan ke Supabase agar perangkat lain & desktop melihat briefing yang sama.
      try {
        final uid = db.auth.currentUser?.id;
        if (uid != null) {
          final DateTime utc = now.toUtc();
          final String day =
              '${utc.year.toString().padLeft(4, '0')}-${utc.month.toString().padLeft(2, '0')}-${utc.day.toString().padLeft(2, '0')}';
          await db.from('summaries').insert({
            'user_id': uid,
            'origin': 'manual',
            'summary_date': day,
            'short_text': result.body,
          });
        }
      } catch (_) {}
    } catch (_) {
      if (_disposed) return;
      _briefingError =
          'Gagal mengambil berita terkini. Periksa koneksi internet lalu coba lagi.';
    } finally {
      _briefingLoading = false;
      if (!_disposed) notifyListeners();
    }
  }

  Future<void> _cacheBriefing(DateTime at) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('novaBriefingId', _briefing.id);
      await prefs.setString('novaBriefingTitle', _briefing.title);
      await prefs.setString('novaBriefingSubtitle', _briefing.subtitle);
      await prefs.setString('novaBriefingBody', _briefing.body);
      await prefs.setString('novaBriefingTime', _briefing.timeLabel);
      await prefs.setString('novaBriefingAt', at.toIso8601String());
    } catch (_) {}
  }

  Future<void> decideProposal(NovaAttentionItem item, bool accept) async {
    final db = _client;
    if (db == null) return;
    if (item.sourceTable == 'approvals') {
      await db
          .from('approvals')
          .update({
            'status': accept ? 'approved' : 'rejected',
            'decided_at': DateTime.now().toUtc().toIso8601String(),
          })
          .eq('id', item.id)
          .eq('status', 'pending')
          .gt('expires_at', DateTime.now().toUtc().toIso8601String());
    } else if (item.sourceTable == 'nova_commands') {
      await db
          .from('nova_commands')
          .update({'status': accept ? 'queued' : 'skipped', 'execute_by': null})
          .eq('id', item.id);
    } else if (item.sourceTable == 'tasks') {
      await db
          .from('tasks')
          .update({'status': accept ? 'selesai' : 'diabaikan'})
          .eq('id', item.id);
    } else if (item.sourceTable == 'nova_tasks') {
      await db.from('nova_tasks').update({'completed': true}).eq('id', item.id);
    }
    if (_pillState == NovaPillVisualState.approval) {
      _pillState = NovaPillVisualState.idle;
    }
    await refreshAll(force: true);
  }

  Future<void> toggleTaskDone(String id, String sourceTable) async {
    final db = _client;
    if (db == null) return;
    if (sourceTable == 'nova_tasks') {
      await db.from('nova_tasks').update({'completed': true}).eq('id', id);
    } else {
      await db.from('tasks').update({'status': 'selesai'}).eq('id', id);
    }
    await refreshAll(force: true);
  }

  /// Sends a live instruction straight to the Windows PC over Supabase Cloud
  /// (`jobs` kind `mobile_live_v1`). Works across ANY network (4G/5G or
  /// different Wi-Fi) whenever Nova Desktop is online; risky actions pause at
  /// the 1-hour Approval Gate inside `Perlu perhatian`.
  Future<bool> runRemoteDesktopCommand(String instruction) async {
    final clean = instruction.trim();
    if (clean.isEmpty || clean.length > 600) return false;
    final db = _client;
    final uid = db?.auth.currentUser?.id;
    if (db == null || uid == null || db.auth.currentSession == null) {
      return false;
    }
    try {
      await db.from('jobs').insert({
        'id': _uuid.v4(),
        'user_id': uid,
        'kind': 'mobile_live_v1',
        'input': {'title': clean},
        'status': 'queued',
      });
      await refreshAll(force: true);
      return true;
    } catch (_) {
      return false;
    }
  }

  Future<bool> queueDesktopCommand(
    String taskTitle, {
    DateTime? executeBy,
  }) async {
    final clean = taskTitle.trim();
    if (clean.isEmpty) return false;
    final db = _client;
    if (db == null || db.auth.currentSession == null) return false;
    final uid = db.auth.currentUser?.id;
    await db.from('nova_commands').upsert({
      'id': _uuid.v4(),
      'owner_id': ?uid,
      'task_title': clean,
      'execute_by': executeBy?.toUtc().toIso8601String(),
      'status': 'queued',
    });
    if (uid != null) {
      await db
          .from('tasks')
          .insert({
            'id': _uuid.v4(),
            'user_id': uid,
            'title': clean,
            'category': 'project',
            'origin': 'manual',
            'origin_ref': 'Nova Mobile',
            'deadline': ?executeBy?.toUtc().toIso8601String(),
            'status': 'baru',
          })
          .catchError((_) {});
    }
    await refreshAll(force: true);
    return true;
  }

  Future<void> activateMode(NovaModeItem target) async {
    _modes = _modes
        .map((m) => m.copyWith(isActive: m.id == target.id))
        .toList();
    setDarkMode(target.theme == 'dark');
    notifyListeners();

    final db = _client;
    final uid = db?.auth.currentUser?.id;
    if (db != null && uid != null) {
      try {
        await db.from('modes').update({'is_active': false}).eq('user_id', uid);
        if (target.persisted) {
          await db
              .from('modes')
              .update({'is_active': true})
              .eq('id', target.id);
        } else {
          await db.from('modes').insert({
            'user_id': uid,
            'name': target.name,
            'theme': target.theme,
            'dnd': target.dnd,
            'playlist_url': target.playlistLabel,
            'is_active': true,
          });
          await refreshAll(force: true);
        }
      } catch (_) {}
    }
  }

  Future<void> saveMode(NovaModeItem mode, {bool isNew = false}) async {
    final db = _client;
    final uid = db?.auth.currentUser?.id;
    if (isNew) {
      _modes = [
        ..._modes.map(
          (m) => m.copyWith(isActive: mode.isActive ? false : m.isActive),
        ),
        mode.copyWith(id: _uuid.v4()),
      ];
    } else {
      _modes = _modes.map((m) {
        if (m.id == mode.id) return mode;
        return mode.isActive ? m.copyWith(isActive: false) : m;
      }).toList();
    }
    if (mode.isActive) {
      setDarkMode(mode.theme == 'dark');
    }
    notifyListeners();

    if (db != null && uid != null) {
      try {
        if (mode.isActive) {
          await db
              .from('modes')
              .update({'is_active': false})
              .eq('user_id', uid);
        }
        if (isNew || !mode.persisted) {
          await db.from('modes').insert({
            'user_id': uid,
            'name': mode.name,
            'theme': mode.theme,
            'dnd': mode.dnd,
            'playlist_url': mode.playlistLabel,
            'is_active': mode.isActive,
          });
        } else {
          await db
              .from('modes')
              .update({
                'name': mode.name,
                'theme': mode.theme,
                'dnd': mode.dnd,
                'playlist_url': mode.playlistLabel,
                'is_active': mode.isActive,
              })
              .eq('id', mode.id);
        }
        await refreshAll(force: true);
      } catch (_) {}
    }
  }

  bool voiceInterruptEnabled = false;
  int _speechWatch = 0;
  String _activeSpeechText = '';
  Completer<void>? _remoteWaitCancel;
  String? _interruptibleJob;

  /// Matches intentional voice interrupt phrases while guarding against
  /// Nova interrupting itself on words contained in its own spoken reply.
  static bool isVoiceInterruptMatch(String words, {String spokenText = ''}) {
    final String low = words.toLowerCase().trim();
    if (low.isEmpty) return false;
    if (RegExp(r'\bnova[, ]+(?:stop|berhenti|diam|tunggu)\b').hasMatch(low)) {
      return true;
    }
    final Match? bare = RegExp(r'\b(stop|berhenti|diam)\b').firstMatch(low);
    if (bare == null) return false;
    final String hit = bare.group(1)!;
    if (spokenText.isNotEmpty && spokenText.toLowerCase().contains(hit)) {
      return false;
    }
    return true;
  }

  void _cancelPendingRemoteWait() {
    final c = _remoteWaitCancel;
    _remoteWaitCancel = null;
    if (c != null && !c.isCompleted) c.complete();
  }

  Future<void> interruptAnswer() async {
    final job = _interruptibleJob;
    _interruptibleJob = null;
    _voiceTurnSeq++;
    _speechWatch++;
    _activeSpeechText = '';
    _cancelPendingRemoteWait();
    final db = _client;
    final uid = db?.auth.currentUser?.id;
    if (job != null && db != null && uid != null) {
      unawaited(db.from('jobs').update({'status': 'cancelled', 'error': 'Diinterupsi dari HP.'})
          .eq('id', job).eq('user_id', uid).eq('kind', 'mobile_live_v1')
          .inFilter('status', ['queued', 'running']).then<void>((_) {}, onError: (Object _) {}));
    }
    await _speech.stop();
    await _stopNativeSpeech();
    if (!_disposed) {
      _pillState = NovaPillVisualState.idle;
      notifyListeners();
    }
  }

  Future<void> _listenForInterrupt(int watch) async {
    int emptyAttempts = 0;
    int thinkingAttempts = 0;
    while (!_disposed &&
        voiceInterruptEnabled &&
        watch == _speechWatch &&
        emptyAttempts < 3 &&
        thinkingAttempts < 10) {
      try {
        final words = await _voiceChannel.invokeMethod<String>('listen');
        if (watch != _speechWatch) return;
        if (words != null &&
            isVoiceInterruptMatch(words, spokenText: _activeSpeechText)) {
          await interruptAnswer();
          return;
        }
        final trimmed = words?.trim() ?? '';
        final wordCount =
            trimmed.isEmpty ? 0 : trimmed.split(RegExp(r'\s+')).length;
        if (trimmed.isNotEmpty &&
            !_activeSpeechText.contains(trimmed.toLowerCase()) &&
            (isRemoteDesktopCommand(trimmed) ||
                (_pillState == NovaPillVisualState.thinking &&
                    wordCount >= 2))) {
          await interruptAnswer();
          await processVoiceOrTextPrompt(trimmed);
          return;
        }
        if (_pillState == NovaPillVisualState.thinking) {
          thinkingAttempts++;
        } else {
          emptyAttempts++;
        }
      } catch (_) {
        return;
      }
      if (emptyAttempts < 3 &&
          thinkingAttempts < 10 &&
          watch == _speechWatch) {
        await Future<void>.delayed(const Duration(milliseconds: 650));
      }
    }
  }

  Future<void> speakText(String text) async {
    final watch = ++_speechWatch;
    _activeSpeechText = text.toLowerCase();
    final monitoring = voiceInterruptEnabled && !_voiceListening;
    if (monitoring) unawaited(_listenForInterrupt(watch));
    try {
      final String mode = voiceLanguageMode;
      final String provider = await _speech.speak(
        text,
        db: _client,
        preferEnglish: mode == 'en',
        languageMode: mode,
        profile: activeVoiceProfile,
        speed: _speechRate,
      );
      _lastTtsProvider = provider;
      _lastTtsError = _speech.lastError;
      if (!_disposed) notifyListeners();
    } catch (err) {
      _lastTtsError = '$err';
    } finally {
      if (watch == _speechWatch) {
        _activeSpeechText = '';
        if (monitoring) {
          _speechWatch++;
          await _stopNativeSpeech();
        }
      }
    }
  }

  /// Starts in-app Android `SpeechRecognizer` listening (no Google speech
  /// activity / bottom sheet is launched). Returns `false` only on fatal errors
  /// (`permission`, `unavailable`, `audio`) so continuous Free Live stops cleanly.
  Future<bool> listenViaAndroidSpeech() async {
    if (_disposed || _voiceListening) return true;
    _bindVoiceChannel();
    _cancelPillTimers();
    _voiceListening = true;
    _voiceReply = '';
    _pillAnswerText = '';
    voiceLevel.value = 0;
    _pillState = NovaPillVisualState.listening;
    notifyListeners();
    try {
      await _speech.stop();
      final String? spoken = await _voiceChannel.invokeMethod<String>('listen');
      if (_disposed) return false;
      _voiceListening = false;
      voiceLevel.value = 0;
      if (spoken == null || spoken.trim().isEmpty) {
        if (_pillState == NovaPillVisualState.listening) {
          _pillState = NovaPillVisualState.idle;
        }
        notifyListeners();
        return true;
      }
      await processVoiceOrTextPrompt(spoken.trim());
      return true;
    } on PlatformException catch (e) {
      if (_disposed) return false;
      _voiceListening = false;
      voiceLevel.value = 0;
      final String message = switch (e.code) {
        'permission' =>
          'Izin mikrofon diperlukan untuk berbicara dengan Nova. Aktifkan izin Mikrofon di Pengaturan Android.',
        'unavailable' =>
          'Pengenalan suara di perangkat belum tersedia. Coba ketik pesan di bawah atau pasang layanan pengenalan suara.',
        'network' =>
          'Pengenalan suara butuh koneksi internet. Periksa jaringan lalu coba lagi.',
        'audio' =>
          'Mikrofon sedang tidak bisa diakses. Tutup aplikasi lain yang memakai mikrofon lalu coba lagi.',
        'busy' => 'Nova masih memproses permintaan sebelumnya.',
        _ =>
          'Suara belum terdengar jelas. Coba ucapkan lagi atau ketik pesan di bawah.',
      };
      if (e.code == 'busy') {
        if (_pillState == NovaPillVisualState.listening) {
          _pillState = NovaPillVisualState.idle;
        }
        notifyListeners();
        return true;
      }
      _showPillError(message);
      return !(e.code == 'permission' ||
          e.code == 'unavailable' ||
          e.code == 'audio');
    }
  }

  /// Cancels native speech recognition (pill stop button / mic toggle).
  Future<void> stopListening() async {
    if (_disposed) return;
    _speechWatch++;
    _voiceTurnSeq++;
    _activeSpeechText = '';
    _cancelPendingRemoteWait();
    await _speech.stop();
    _voiceListening = false;
    voiceLevel.value = 0;
    _cancelPillTimers();
    await _stopNativeSpeech();
    if (_disposed) return;
    _pillAnswerText = '';
    if (_pillState != NovaPillVisualState.idle) {
      _pillState = NovaPillVisualState.idle;
    }
    notifyListeners();
  }

  static final RegExp _sttTypoRe = RegExp(
    r'\b(?:'
    r'(bura|bukak|bukaa|buka\s+in)'
    r'|(cendela)'
    r'|(ccpt|ccpd|cat\s*gpt|cet\s*gpt|chat\s*gbt|chat\s*g\s*pt|chagpt|cgpt)'
    r'|(cct|c\s+c\s+t|cat\s*cut|cap\s*cut|cap\s*cat|cap\s*card|kep\s*cut|kep\s*kat|kap\s*cut|kap\s*kat|cup\s*cut|cepcut|ceptut)'
    r'|(gugel\s*krome?|google\s*krome?|gugle\s*chrome)'
    r'|(whatapp|watsap|watsapp|wa\s+app)'
    r'|(blander|blendar)'
    r')\b',
    caseSensitive: false,
  );

  /// Single-pass normalizer for frequent Indonesian/English STT misrecognitions
  /// (e.g. `"CCT"` / `"cat Cut"` -> `"CapCut"`, `"CCPD"` -> `"ChatGPT"`).
  static String normalizeSpokenTranscript(String text) {
    if (text.isEmpty) return text;
    return text.replaceAllMapped(_sttTypoRe, (m) {
      if (m.group(4) != null) return 'CapCut';
      if (m.group(3) != null) return 'ChatGPT';
      if (m.group(1) != null) return 'buka';
      if (m.group(2) != null) return 'jendela';
      if (m.group(5) != null) return 'Google Chrome';
      if (m.group(6) != null) return 'WhatsApp';
      if (m.group(7) != null) return 'Blender';
      return m.group(0) ?? '';
    });
  }

  static final RegExp _remoteDeviceRe =
      RegExp(r'\b(?:di|ke)\s+(?:laptop|pc|desktop|windows)\b');
  static final RegExp _remoteNegOrQuestionRe = RegExp(
    r'(?:\?|\b(?:jangan|gak\s+usah|ga\s+usah|nggak\s+usah|tidak\s+usah|batal(?:kan)?|apakah|bagaimana|gimana|kenapa|mengapa|cara\s+)\b)',
  );
  static final RegExp _remoteActionRe = RegExp(
    r'\b(?:buka(?:kan|in)?|di\s*buka(?:kan|in)?|open|tutup(?:kan|in)?|di\s*tutup(?:kan|in)?|nutup(?:in)?|close|'
    r'matikan|matiin|matin|di\s*mati(?:kan|in)|keluar(?:kan)?(?:\s+dari)?|hentikan|di\s*hentikan|quit|exit|kill|'
    r'kontrol\s+layar|lihat\s+layar|cek\s+layar|periksa\s+layar|'
    r'status\s+laptop|cek\s+status\s+laptop|jam\s+laptop|cek\s+jam\s+laptop|'
    r'jalankan|jalanin|di\s*jalankan|launch|start|klik|ketik|tekan|scroll|gulir(?:kan)?|geser|rapikan|screenshot|tangkap\s+layar|riset)\b',
  );

  /// Detects phrases meant to control the Windows PC directly in any natural
  /// word order (active or passive, e.g. `"blender 3d tolong ditutup"`).
  static bool isRemoteDesktopCommand(String text) {
    final String low = normalizeSpokenTranscript(text).toLowerCase().trim();
    if (low.isEmpty) return false;
    if (_remoteDeviceRe.hasMatch(low)) {
      return true;
    }
    if (_remoteNegOrQuestionRe.hasMatch(low)) {
      return false;
    }
    return _remoteActionRe.hasMatch(low);
  }

  /// Inserts a `mobile_live_v1` job, waits for PC execution/approval via
  /// Supabase Realtime (with polling fallback), and speaks the verified status
  /// back on the phone unless superseded/cancelled by [seq].
  Future<void> executeRemoteCommandAndReply(String input, {int? seq}) async {
    final String clean = normalizeSpokenTranscript(input.trim());
    if (clean.isEmpty) return;
    if (seq != null && seq != _voiceTurnSeq) return;
    _cancelPillTimers();
    _voiceTranscript = '“$clean”';
    _voiceListening = false;
    _pillState = NovaPillVisualState.thinking;
    _pillAnswerText = '';
    notifyListeners();

    final db = _client;
    final uid = db?.auth.currentUser?.id;
    if (db == null || uid == null || db.auth.currentSession == null) {
      await _completeVoiceReply(
        'Masuk dengan Google terlebih dahulu agar perintah dapat dikirim ke Windows PC.',
        seq: seq,
      );
      return;
    }

    final String jobId = _uuid.v4();
    final List<Map<String, dynamic>> pushQueue = [];
    Completer<void>? wake;
    final Completer<void> cancelSignal = Completer<void>();
    _cancelPendingRemoteWait();
    _remoteWaitCancel = cancelSignal;

    // Subscribe concurrently with the insert. Polling covers cold connections.
    unawaited(_ensureJobsRealtimeSubscribed(db, uid));
    if (_disposed ||
        cancelSignal.isCompleted ||
        (seq != null && seq != _voiceTurnSeq)) {
      if (identical(_remoteWaitCancel, cancelSignal)) _remoteWaitCancel = null;
      return;
    }

    _pendingJobListeners[jobId] = (row) {
      pushQueue.add(row);
      final w = wake;
      if (w != null && !w.isCompleted) w.complete();
    };

    try {
      try {
        await db.from('jobs').insert({
          'id': jobId,
          'user_id': uid,
          'kind': 'mobile_live_v1',
          'input': {'title': clean},
          'status': 'queued',
        });
        if (!cancelSignal.isCompleted) {
          _interruptibleJob = jobId;
          if (voiceInterruptEnabled && !_voiceListening) {
            unawaited(_listenForInterrupt(++_speechWatch));
          }
        }
      } catch (_) {
        await _completeVoiceReply(
          'Gagal mengirim perintah ke Supabase Cloud. Periksa koneksi internet Anda.',
          seq: seq,
        );
        return;
      }

      final DateTime deadline = DateTime.now().add(const Duration(seconds: 20));
      while (!_disposed &&
          !cancelSignal.isCompleted &&
          (seq == null || seq == _voiceTurnSeq) &&
          DateTime.now().isBefore(deadline)) {
        Map<String, dynamic>? row;
        if (pushQueue.isNotEmpty) {
          row = pushQueue.removeAt(0);
        } else {
          wake = Completer<void>();
          await Future.any<void>([
            wake.future,
            cancelSignal.future,
            Future<void>.delayed(const Duration(milliseconds: 700)),
          ]);
          wake = null;
          if (_disposed ||
              cancelSignal.isCompleted ||
              (seq != null && seq != _voiceTurnSeq)) {
            return;
          }
          if (pushQueue.isNotEmpty) {
            row = pushQueue.removeAt(0);
          } else {
            try {
              row = await db
                  .from('jobs')
                  .select('status,result,error')
                  .eq('user_id', uid)
                  .eq('id', jobId)
                  .maybeSingle();
            } catch (_) {}
          }
        }
        if (row == null) continue;
        final String st = (row['status'] ?? '').toString();
        final dynamic res = row['result'];
        if (st == 'done') {
          final String reply =
              (res is Map ? res['reply'] : null)?.toString() ??
              'Perintah selesai dijalankan di Windows PC.';
          unawaited(refreshAll(force: true));
          await _completeVoiceReply(reply, seq: seq);
          return;
        }
        if (st == 'failed' || st == 'cancelled') {
          final String err =
              (row['error'] ?? 'Perintah gagal di Windows PC.').toString();
          unawaited(refreshAll(force: true));
          await _completeVoiceReply(err, seq: seq);
          return;
        }
        if (st == 'running' && res is Map && res['approval'] is Map) {
          final String summary =
              (res['approval']['summary'] ?? 'Aksi butuh persetujuan Anda.')
                  .toString();
          await refreshAll(force: true);
          await _completeVoiceReply(
            'Menunggu persetujuan di menu Perlu perhatian: $summary',
            seq: seq,
          );
          return;
        }
      }

      if (_disposed ||
          cancelSignal.isCompleted ||
          (seq != null && seq != _voiceTurnSeq)) {
        return;
      }
      await refreshAll(force: true);
      await _completeVoiceReply(
        _desktopOnline
            ? 'Perintah dikirim ke Windows PC dan masih diproses. Pantau hasilnya di tab Tugas.'
            : 'Windows PC sedang offline. Perintah mengantre di cloud sampai PC menyala kembali.',
        seq: seq,
      );
    } finally {
      _pendingJobListeners.remove(jobId);
      if (_interruptibleJob == jobId) _interruptibleJob = null;
      if (identical(_remoteWaitCancel, cancelSignal)) {
        _remoteWaitCancel = null;
      }
    }
  }

  /// Speaks [reply], then keeps the Nova Pill `Kartu jawaban` open until the
  /// user dismisses it or starts a new turn (no 6-10s auto-close).
  Future<void> _completeVoiceReply(String reply, {int? seq}) async {
    if (seq != null && seq != _voiceTurnSeq) return;
    if (voiceInterruptEnabled && _pillState == NovaPillVisualState.thinking) {
      _speechWatch++;
      await _stopNativeSpeech();
      if (_disposed || (seq != null && seq != _voiceTurnSeq)) return;
    }
    _voiceReply = reply;
    _voiceListening = false;
    voiceLevel.value = 0;
    _pillAnswerText = reply;
    if (!_disposed) {
      _pillState = NovaPillVisualState.speaking;
      notifyListeners();
    }
    await speakText(reply);
    if (_disposed || (seq != null && seq != _voiceTurnSeq)) return;
    _pillAnswerTimer?.cancel();
    _pillAnswerSeconds = 0;
    _pillState = NovaPillVisualState.answer;
    notifyListeners();
  }

  Future<void> processVoiceOrTextPrompt(String input) async {
    final clean = normalizeSpokenTranscript(input.trim());
    if (clean.isEmpty) return;
    // Interruption support: stop active TTS and invalidate any previous in-flight turn.
    final int seq = ++_voiceTurnSeq;
    unawaited(_speech.stop());
    _cancelPillTimers();
    _voiceTranscript = '“$clean”';
    _voiceListening = false;
    _pillState = NovaPillVisualState.thinking;
    _pillAnswerText = '';
    notifyListeners();

    final RegExp addTaskRegex = RegExp(
      r'^(?:catat(?:kan)?|tambah(?:kan)?|buat(?:kan)?)\s+tugas\s+(.+)$',
      caseSensitive: false,
    );
    final Match? match = addTaskRegex.firstMatch(clean);
    if (match != null) {
      final taskTitle = match.group(1)!.trim();
      final saved = await queueDesktopCommand(taskTitle);
      await _completeVoiceReply(
        saved
            ? 'Tugas "$taskTitle" sudah dicatat dan dikirim ke antrean desktop.'
            : 'Tugas "$taskTitle" dicatat sementara di aplikasi.',
        seq: seq,
      );
      return;
    }

    final Match? phoneAppMatch = RegExp(
      r'^(?:buka|open)\s+(?:aplikasi\s+)?(.+?)\s+di\s+hp$',
      caseSensitive: false,
    ).firstMatch(clean);
    if (phoneAppMatch != null) {
      final appName = phoneAppMatch.group(1)!.trim();
      final ok = await launchPhoneApp(appName);
      await _completeVoiceReply(
        ok ? '$appName dibuka di HP.' : 'Aplikasi "$appName" tidak ditemukan di HP.',
        seq: seq,
      );
      return;
    }

    // Route clear PC control phrases directly to Windows PC via Supabase Cloud.
    if (isRemoteDesktopCommand(clean)) {
      await executeRemoteCommandAndReply(clean, seq: seq);
      return;
    }

    if (RegExp(
      r'\b(agenda|jadwal|status laptop|antrean)\b',
      caseSensitive: false,
    ).hasMatch(clean)) {
      await refreshAll(force: true);
      final labels = _attentionItems.map((e) => e.title).toList();
      await _completeVoiceReply(
        agendaSpeech(labels, _desktopOnline, _proposals.length),
        seq: seq,
      );
      return;
    }

    // Call Supabase Edge Function `ai-proxy` with JWT (keys never live on mobile!)
    final db = _client;
    if (db != null && db.auth.currentSession != null) {
      try {
        final resp = await db.functions.invoke(
          'ai-proxy',
          body: {
            'action': 'chat',
            'system_prompt':
                'Kamu adalah Nova, asisten pribadi Alvin di Indonesia. Jawab singkat, ramah, jelas, dan bantu merangkum agenda atau saran tindakan (maksimal 3 kalimat). Status laptop: ${_desktopOnline ? "Online" : "Offline"}. Mode aktif: ${activeMode.name}. Jumlah perhatian: ${_attentionItems.length}.',
            'messages': [
              {'role': 'user', 'content': clean},
            ],
          },
        );
        final String reply = extractAiReply(resp.data);
        final String usedProv =
            (resp.data is Map ? (resp.data['provider'] ?? '') : '')
                .toString()
                .toLowerCase();
        if (reply.isNotEmpty) {
          recordUsage(
            usedProv.contains('gemini') ? 'gemini_flash' : 'deepseek',
          );
          await _completeVoiceReply(reply, seq: seq);
          return;
        }
      } catch (e) {
        if ('$e'.contains('429')) {
          recordUsage('gemini_flash', rateLimited: true);
        }
      }
    }

    await _completeVoiceReply(
      'Saya belum bisa menjangkau server AI Nova untuk "$clean". Periksa koneksi internet lalu coba lagi.',
      seq: seq,
    );
  }

  static String _timeLabel(DateTime? dt) {
    final DateTime local = (dt ?? DateTime.now()).toLocal();
    final hh = local.hour.toString().padLeft(2, '0');
    final mm = local.minute.toString().padLeft(2, '0');
    return '$hh.$mm WIB';
  }

  static String _formatIso(String raw) {
    final dt = DateTime.tryParse(raw)?.toLocal();
    if (dt == null) return raw;
    final hh = dt.hour.toString().padLeft(2, '0');
    final mm = dt.minute.toString().padLeft(2, '0');
    return '${dt.day}/${dt.month} · $hh.$mm WIB';
  }

  static String _capitalize(String raw) {
    if (raw.isEmpty) return raw;
    return raw[0].toUpperCase() + raw.substring(1);
  }
}
