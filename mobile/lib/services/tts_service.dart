import 'dart:async';
import 'dart:collection';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import 'edge_tts_client.dart';

/// Speech speed presets displayed as a segmented slider in Pengaturan Suara.
enum NovaSpeechRate {
  lambat('Lambat', -12, 0.40),
  normal('Normal', 0, 0.48),
  cepat('Cepat', 12, 0.56);

  const NovaSpeechRate(this.label, this.edgePercentDelta, this.deviceRate);

  final String label;
  final int edgePercentDelta;
  final double deviceRate;

  static NovaSpeechRate fromName(String raw) {
    for (final v in values) {
      if (v.label.toLowerCase() == raw.trim().toLowerCase() ||
          v.name.toLowerCase() == raw.trim().toLowerCase()) {
        return v;
      }
    }
    return NovaSpeechRate.normal;
  }
}

final RegExp _idHintPattern = RegExp(
  r'\b(yang|dan|di|ke|dari|ini|itu|untuk|dengan|tidak|ada|kamu|saya|aku|anda|'
  r'hari|tugas|email|pesan|tolong|bisa|mau|kalau|sudah|belum|sebentar|oke|'
  r'siap|besok|pagi|siang|sore|malam|halo|selamat|jadwal|rapat|berkas|folder|'
  r'mode|belajar|kerja|setujui|tolak|buka|ringkas|ringkasan|semua|sistem|'
  r'aktif|bantu|membantu|laptop|agenda|pengaturan|suara|terima|kasih)\b',
  caseSensitive: false,
);

final RegExp _enHintPattern = RegExp(
  r'\b(the|and|for|with|this|that|please|what|when|where|how|your|have|has|'
  r'from|are|is|am|can|will|would|hello|good|morning|afternoon|evening|sir|'
  r'ready|online|offline|schedule|meeting|deadline|summary|folder|research|'
  r'today|tomorrow|check|open|task|tasks|system|systems|all|desktop|help|'
  r'assist|voice|settings|message|messages|briefing|status|thank|you)\b',
  caseSensitive: false,
);

/// Detects whether [text] is predominantly Indonesian (`'id'`) or English (`'en'`).
String detectSpeechLanguage(String text) {
  final String clean = text.trim();
  if (clean.isEmpty) return 'id';
  final int idHits = _idHintPattern.allMatches(clean).length;
  final int enHits = _enHintPattern.allMatches(clean).length;
  if (enHits > idHits && enHits >= 2) return 'en';
  if (idHits == 0 && enHits >= 1) return 'en';
  return 'id';
}

/// Converts user-facing `voiceLanguagePref` text into `'auto'`, `'id'`, or `'en'`.
String resolveLanguageMode(String pref) {
  final String lower = pref.toLowerCase();
  if (lower.contains('otomatis')) return 'auto';
  if (lower.contains('inggris') || lower.contains('english')) return 'en';
  if (lower.contains('indonesia')) return 'id';
  return 'auto';
}

/// Curated free bilingual (Bahasa Indonesia & English) neural voices.
class NovaVoiceProfile {
  const NovaVoiceProfile({
    required this.id,
    required this.displayName,
    required this.gender,
    required this.badge,
    required this.description,
    required this.edgeVoiceId,
    required this.edgeRateId,
    required this.edgePitchId,
    required this.edgeVoiceEn,
    required this.edgeRateEn,
    required this.edgePitchEn,
    required this.geminiVoice,
    required this.localLangId,
    required this.localLangEn,
    required this.localPitch,
    required this.sampleTextId,
    required this.sampleTextEn,
  });

  final String id;
  final String displayName;
  final String gender; // 'male' | 'female'
  final String badge;
  final String description;
  final String edgeVoiceId;
  final int edgeRateId;
  final int edgePitchId;
  final String edgeVoiceEn;
  final int edgeRateEn;
  final int edgePitchEn;
  final String geminiVoice;
  final String localLangId;
  final String localLangEn;
  final double localPitch;
  final String sampleTextId;
  final String sampleTextEn;

  bool get isMale => gender == 'male';

  /// Resolves `'id'` or `'en'` honoring [languageMode] (`'auto'`, `'id'`, `'en'`).
  String resolveLanguage(String text, {String languageMode = 'auto'}) {
    if (languageMode == 'id' || languageMode == 'en') return languageMode;
    return detectSpeechLanguage(text);
  }

  /// Returns `(edgeVoice, rateStr, pitchStr)` for [lang] and [speed].
  ({String voice, String rate, String pitch, String localLang}) resolveTarget(
    String lang,
    NovaSpeechRate speed,
  ) {
    final bool isEn = lang == 'en';
    final int baseRate = isEn ? edgeRateEn : edgeRateId;
    final int basePitch = isEn ? edgePitchEn : edgePitchId;
    final int totalRate = (baseRate + speed.edgePercentDelta).clamp(-35, 35);
    return (
      voice: isEn ? edgeVoiceEn : edgeVoiceId,
      rate: totalRate >= 0 ? '+$totalRate%' : '$totalRate%',
      pitch: basePitch >= 0 ? '+${basePitch}Hz' : '${basePitch}Hz',
      localLang: isEn ? localLangEn : localLangId,
    );
  }

  String sampleFor(String lang) => lang == 'en' ? sampleTextEn : sampleTextId;

  String formatEdgeRate(NovaSpeechRate speed, {String lang = 'id'}) =>
      resolveTarget(lang, speed).rate;

  String formatEdgePitch({String lang = 'id'}) =>
      resolveTarget(lang, NovaSpeechRate.normal).pitch;
}

const List<NovaVoiceProfile> kNovaVoices = [
  NovaVoiceProfile(
    id: 'jarvis_ardi',
    displayName: 'Jarvis (Ardi)',
    gender: 'male',
    badge: 'Jarvis · ID/EN',
    description: 'Berat & tenang · Ardi / Ryan',
    edgeVoiceId: 'id-ID-ArdiNeural',
    edgeRateId: -4,
    edgePitchId: -10,
    edgeVoiceEn: 'en-GB-RyanNeural',
    edgeRateEn: -4,
    edgePitchEn: -6,
    geminiVoice: 'Charon',
    localLangId: 'id-ID',
    localLangEn: 'en-GB',
    localPitch: 0.80,
    sampleTextId:
        'Halo, saya Nova. Semua sistem aktif dan siap membantu Anda hari ini.',
    sampleTextEn:
        'Good afternoon, sir. All desktop systems are online and ready to assist.',
  ),
  NovaVoiceProfile(
    id: 'ardi_natural',
    displayName: 'Ardi',
    gender: 'male',
    badge: 'Pria · ID/EN',
    description: 'Natural & ramah · Ardi / Andrew',
    edgeVoiceId: 'id-ID-ArdiNeural',
    edgeRateId: 0,
    edgePitchId: 0,
    edgeVoiceEn: 'en-US-AndrewMultilingualNeural',
    edgeRateEn: 0,
    edgePitchEn: 0,
    geminiVoice: 'Orus',
    localLangId: 'id-ID',
    localLangEn: 'en-US',
    localPitch: 0.95,
    sampleTextId: 'Halo, ini suara Ardi untuk Nova. Ada yang bisa saya bantu?',
    sampleTextEn:
        'Hello, this is Ardi speaking for Nova. What can I help you with today?',
  ),
  NovaVoiceProfile(
    id: 'brian_multi',
    displayName: 'Brian',
    gender: 'male',
    badge: 'Pria · ID/EN',
    description: 'Hangat & dalam · Multilingua',
    edgeVoiceId: 'en-US-BrianMultilingualNeural',
    edgeRateId: -2,
    edgePitchId: -4,
    edgeVoiceEn: 'en-US-BrianMultilingualNeural',
    edgeRateEn: -2,
    edgePitchEn: -4,
    geminiVoice: 'Fenrir',
    localLangId: 'id-ID',
    localLangEn: 'en-US',
    localPitch: 0.88,
    sampleTextId:
        'Halo, saya Nova dengan suara Brian. Siap merangkum agenda Anda.',
    sampleTextEn:
        'Hello, I am Nova with the Brian voice. Ready to summarize your agenda.',
  ),
  NovaVoiceProfile(
    id: 'andrew_multi',
    displayName: 'Andrew',
    gender: 'male',
    badge: 'Pria · ID/EN',
    description: 'Modern & santai · Multilingua',
    edgeVoiceId: 'en-US-AndrewMultilingualNeural',
    edgeRateId: 0,
    edgePitchId: 0,
    edgeVoiceEn: 'en-US-AndrewMultilingualNeural',
    edgeRateEn: 0,
    edgePitchEn: 0,
    geminiVoice: 'Puck',
    localLangId: 'id-ID',
    localLangEn: 'en-US',
    localPitch: 0.96,
    sampleTextId:
        'Halo, ini suara Andrew. Kabari saja jika ada tugas untuk laptop.',
    sampleTextEn:
        'Hey, this is Andrew. Just let me know if you have a task for your laptop.',
  ),
  NovaVoiceProfile(
    id: 'ryan_jarvis',
    displayName: 'Ryan (Jarvis UK)',
    gender: 'male',
    badge: 'Jarvis · ID/EN',
    description: 'Aksen British · Ryan UK / Ardi',
    edgeVoiceId: 'id-ID-ArdiNeural',
    edgeRateId: -4,
    edgePitchId: -10,
    edgeVoiceEn: 'en-GB-RyanNeural',
    edgeRateEn: -4,
    edgePitchEn: -6,
    geminiVoice: 'Charon',
    localLangId: 'id-ID',
    localLangEn: 'en-GB',
    localPitch: 0.84,
    sampleTextId:
        'Selamat datang kembali. Semua layanan desktop sudah terhubung dan siap.',
    sampleTextEn:
        'Good afternoon, sir. All systems are online and standing by.',
  ),
  NovaVoiceProfile(
    id: 'gadis_id',
    displayName: 'Gadis',
    gender: 'female',
    badge: 'Wanita · ID/EN',
    description: 'Natural & jernih · Gadis / Ava',
    edgeVoiceId: 'id-ID-GadisNeural',
    edgeRateId: 0,
    edgePitchId: 0,
    edgeVoiceEn: 'en-US-AvaMultilingualNeural',
    edgeRateEn: 0,
    edgePitchEn: 0,
    geminiVoice: 'Kore',
    localLangId: 'id-ID',
    localLangEn: 'en-US',
    localPitch: 1.08,
    sampleTextId: 'Halo, ini suara Gadis untuk Nova. Siap membantu jadwal Anda.',
    sampleTextEn:
        'Hello, this is Gadis for Nova. I am ready to organize your schedule.',
  ),
  NovaVoiceProfile(
    id: 'ava_multi',
    displayName: 'Ava',
    gender: 'female',
    badge: 'Wanita · ID/EN',
    description: 'Cerah & ekspresif · Multilingua',
    edgeVoiceId: 'en-US-AvaMultilingualNeural',
    edgeRateId: 0,
    edgePitchId: 0,
    edgeVoiceEn: 'en-US-AvaMultilingualNeural',
    edgeRateEn: 0,
    edgePitchEn: 0,
    geminiVoice: 'Aoede',
    localLangId: 'id-ID',
    localLangEn: 'en-US',
    localPitch: 1.10,
    sampleTextId:
        'Halo, saya Ava. Saya siap membacakan briefing dan pesan penting Anda.',
    sampleTextEn:
        'Hi, I am Ava. I am ready to read your briefing and important messages.',
  ),
  NovaVoiceProfile(
    id: 'emma_multi',
    displayName: 'Emma',
    gender: 'female',
    badge: 'Wanita · ID/EN',
    description: 'Halus & lembut · Multilingua',
    edgeVoiceId: 'en-US-EmmaMultilingualNeural',
    edgeRateId: 0,
    edgePitchId: 0,
    edgeVoiceEn: 'en-US-EmmaMultilingualNeural',
    edgeRateEn: 0,
    edgePitchEn: 0,
    geminiVoice: 'Zephyr',
    localLangId: 'id-ID',
    localLangEn: 'en-US',
    localPitch: 1.12,
    sampleTextId: 'Halo, ini suara Emma untuk Nova. Semoga hari Anda lancar.',
    sampleTextEn:
        'Hello, this is Emma for Nova. Wishing you a smooth and productive day.',
  ),
];

NovaVoiceProfile findNovaVoiceProfile(String id) {
  for (final v in kNovaVoices) {
    if (v.id == id) return v;
  }
  return kNovaVoices.first;
}

class _CachedAudio {
  const _CachedAudio(this.bytes, this.ext, this.provider);

  final Uint8List bytes;
  final String ext; // 'mp3' | 'wav'
  final String provider;
}

/// Natural free bilingual (ID & EN) voice output for Nova Mobile.
///
/// Priority:
/// 1. Free Microsoft Edge Neural TTS ([EdgeTtsClient]) directly over WSS
///    (auto-detects Indonesian vs English per sentence/text, zero API key).
/// 2. Gemini TTS via Supabase `ai-proxy` (`action: tts`) matching the chosen
///    voice profile.
/// 3. On-device [FlutterTts] only as an offline emergency fallback, tuned to
///    match male/female pitch and active language (`id-ID` / `en-US` / `en-GB`).
class NovaSpeechService {
  int _epoch = 0;
  Completer<void>? _playing;
  static const String defaultVoiceId = 'jarvis_ardi';
  static const int _maxCacheEntries = 20;

  final FlutterTts _deviceTts = FlutterTts();
  final AudioPlayer _player = AudioPlayer();
  final LinkedHashMap<String, _CachedAudio> _cache =
      LinkedHashMap<String, _CachedAudio>();
  int _tempSlot = 0;
  bool _disposed = false;

  String lastProvider = '';
  String lastError = '';

  NovaSpeechService() {
    unawaited(_player.setReleaseMode(ReleaseMode.stop).catchError((_) {}));
  }

  /// Speaks [text] aloud using [profile], [speed], and [languageMode]
  /// (`'auto'`, `'id'`, or `'en'`), returning the active engine name.
  Future<String> speak(
    String text, {
    SupabaseClient? db,
    required bool preferEnglish,
    NovaVoiceProfile? profile,
    NovaSpeechRate speed = NovaSpeechRate.normal,
    String languageMode = '',
    String voiceName = '',
  }) async {
    final String clean = text.trim();
    if (clean.isEmpty || _disposed) return 'none';
    final int epoch = ++_epoch;
    await _stopPlaybackOnly();
    if (_disposed || epoch != _epoch) return 'none';

    final NovaVoiceProfile chosen = profile ??
        (voiceName.isNotEmpty
            ? findNovaVoiceProfile(voiceName)
            : kNovaVoices.first);
    final String effectiveMode =
        languageMode.isNotEmpty ? languageMode : (preferEnglish ? 'en' : 'auto');
    final String lang = chosen.resolveLanguage(
      clean,
      languageMode: effectiveMode,
    );
    final target = chosen.resolveTarget(lang, speed);
    final String cacheKey =
        '${target.voice}|${target.rate}|${target.pitch}|$clean';
    lastError = '';

    // Check LRU cache first.
    final _CachedAudio? cached = _cache.remove(cacheKey);
    if (cached != null) {
      _cache[cacheKey] = cached;
      final bool played = await _playBytes(cached.bytes, cached.ext, clean, epoch);
      if (played) {
        lastProvider = cached.provider;
        return cached.provider;
      }
    }

    // 1. Free Microsoft Edge Neural TTS (bilingual ID/EN, zero API key).
    try {
      final Uint8List mp3 = await EdgeTtsClient.synthesize(
        text: clean,
        voice: target.voice,
        rate: target.rate,
        pitch: target.pitch,
        timeout: Duration(seconds: clean.length <= 200 ? 7 : 12),
      );
      if (mp3.isNotEmpty && !_disposed && epoch == _epoch) {
        _remember(cacheKey, _CachedAudio(mp3, 'mp3', 'edge-tts'));
        final bool played = await _playBytes(mp3, 'mp3', clean, epoch);
        if (played) {
          lastProvider = 'edge-tts';
          return 'edge-tts';
        }
      }
    } catch (err) {
      lastError = 'Edge TTS: $err';
    }

    if (_disposed || epoch != _epoch) return 'none';

    // 2. Gemini TTS via Supabase ai-proxy (uses matching male/female preset).
    if (db != null && db.auth.currentSession != null) {
      final Uint8List? wav = await _synthesizeGemini(
        db: db,
        text: clean,
        voiceName: chosen.geminiVoice,
      );
      if (wav != null && wav.isNotEmpty && !_disposed && epoch == _epoch) {
        _remember(cacheKey, _CachedAudio(wav, 'wav', 'gemini-tts'));
        final bool played = await _playBytes(wav, 'wav', clean, epoch);
        if (played) {
          lastProvider = 'gemini-tts';
          return 'gemini-tts';
        }
      }
    }

    if (_disposed || epoch != _epoch) return 'none';

    // 3. Offline on-device TTS fallback tuned to profile pitch/rate & language.
    await _speakDevice(
      clean,
      epoch: epoch,
      localLang: target.localLang,
      pitch: chosen.localPitch,
      speed: speed,
    );
    lastProvider = 'device-tts';
    return 'device-tts';
  }

  void _remember(String key, _CachedAudio item) {
    _cache[key] = item;
    while (_cache.length > _maxCacheEntries) {
      _cache.remove(_cache.keys.first);
    }
  }

  Future<bool> _playBytes(Uint8List bytes, String ext, String text, int epoch) async {
    final Duration limit = Duration(
      seconds: (text.length / 8).ceil().clamp(10, 120),
    );
    try {
      _tempSlot = (_tempSlot + 1) % 4;
      final File file = File(
        '${Directory.systemTemp.path}${Platform.pathSeparator}nova_tts_$_tempSlot.$ext',
      );
      await file.writeAsBytes(bytes, flush: true);
      if (_disposed || epoch != _epoch) return false;
      final Completer<void> done = _playing = Completer<void>();
      final StreamSubscription<void> sub = _player.onPlayerComplete.listen((_) {
        if (!done.isCompleted) done.complete();
      });
      try {
        await _player.play(DeviceFileSource(file.path));
        await done.future.timeout(limit, onTimeout: () {});
        return true;
      } finally {
        await sub.cancel();
      }
    } catch (_) {
      if (epoch != _epoch) return false;
      try {
        final Completer<void> done = _playing = Completer<void>();
        final StreamSubscription<void> sub =
            _player.onPlayerComplete.listen((_) {
          if (!done.isCompleted) done.complete();
        });
        try {
          await _player.play(
            BytesSource(
              bytes,
              mimeType: ext == 'mp3' ? 'audio/mpeg' : 'audio/wav',
            ),
          );
          await done.future.timeout(limit, onTimeout: () {});
          return true;
        } finally {
          await sub.cancel();
        }
      } catch (err) {
        lastError = 'Player: $err';
        return false;
      }
    }
  }

  Future<Uint8List?> _synthesizeGemini({
    required SupabaseClient db,
    required String text,
    required String voiceName,
  }) async {
    try {
      final resp = await db.functions
          .invoke(
            'ai-proxy',
            body: {'action': 'tts', 'text': text, 'voice_name': voiceName},
          )
          .timeout(const Duration(seconds: 12));
      final dynamic data = resp.data;
      if (data is! Map) return null;
      final String b64 = (data['audio_base64'] ?? '').toString().trim();
      if (b64.isEmpty) return null;
      final Uint8List raw = base64Decode(b64);
      if (raw.length < 4) return null;
      return isRiffWav(raw) ? raw : wrapPcmAsWav(raw);
    } catch (err) {
      lastError = 'Gemini TTS: $err';
      return null;
    }
  }

  Future<void> _speakDevice(
    String text, {
    required int epoch,
    required String localLang,
    required double pitch,
    required NovaSpeechRate speed,
  }) async {
    try {
      await _deviceTts.setLanguage(localLang);
      await _deviceTts.setSpeechRate(speed.deviceRate);
      await _deviceTts.setPitch(pitch);
      await _deviceTts.awaitSpeakCompletion(true);
      if (epoch == _epoch) await _deviceTts.speak(text);
    } catch (_) {}
  }

  Future<void> _stopPlaybackOnly() async {
    final playing = _playing;
    _playing = null;
    if (playing != null && !playing.isCompleted) playing.complete();
    try {
      await _player.stop();
    } catch (_) {}
    try {
      await _deviceTts.stop();
    } catch (_) {}
  }

  Future<void> stop() async {
    _epoch++;
    await _stopPlaybackOnly();
  }

  Future<void> dispose() async {
    _disposed = true;
    _cache.clear();
    await stop();
    try {
      await _player.dispose();
    } catch (_) {}
  }
}

/// True when [bytes] starts with the RIFF/WAVE container header.
bool isRiffWav(Uint8List bytes) =>
    bytes.length >= 4 &&
    bytes[0] == 0x52 &&
    bytes[1] == 0x49 &&
    bytes[2] == 0x46 &&
    bytes[3] == 0x46;

/// Wraps raw 24 kHz mono 16-bit PCM (Gemini TTS output) into a playable WAV.
Uint8List wrapPcmAsWav(
  Uint8List pcm, {
  int sampleRate = 24000,
  int channels = 1,
  int bitsPerSample = 16,
}) {
  final int byteRate = sampleRate * channels * bitsPerSample ~/ 8;
  final int blockAlign = channels * bitsPerSample ~/ 8;
  final ByteData header = ByteData(44);

  void asciiStr(int offset, String value) {
    for (int i = 0; i < value.length; i++) {
      header.setUint8(offset + i, value.codeUnitAt(i));
    }
  }

  asciiStr(0, 'RIFF');
  header.setUint32(4, 36 + pcm.length, Endian.little);
  asciiStr(8, 'WAVE');
  asciiStr(12, 'fmt ');
  header.setUint32(16, 16, Endian.little);
  header.setUint16(20, 1, Endian.little); // PCM
  header.setUint16(22, channels, Endian.little);
  header.setUint32(24, sampleRate, Endian.little);
  header.setUint32(28, byteRate, Endian.little);
  header.setUint16(32, blockAlign, Endian.little);
  header.setUint16(34, bitsPerSample, Endian.little);
  asciiStr(36, 'data');
  header.setUint32(40, pcm.length, Endian.little);

  final Uint8List out = Uint8List(44 + pcm.length);
  out.setRange(0, 44, header.buffer.asUint8List());
  out.setRange(44, out.length, pcm);
  return out;
}
