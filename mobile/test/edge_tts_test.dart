import 'package:flutter_test/flutter_test.dart';
import 'package:nova_mobile/services/edge_tts_client.dart';
import 'package:nova_mobile/services/tts_service.dart';

void main() {
  test('Sec-MS-GEC v2 matches edge-tts 7.4.2 reference vectors exactly', () {
    final Map<double, String> expected = {
      0: '52BC7A17B50DFEC9-28C4394775C8751CD2F6859C030C06DB1489ACAB3B3A7651831FC26895177ED6',
      1700000000:
          '2CD23A2CA0B2595A-F3C846C370E05F9CC83ACC5F995C5F5D87A4D0F14CE8936A0F902E64099E38A2',
      1735123456:
          'E19666D6FBF15DBE-221D1C3A50B6824296A80643DFB6B4637F4346F5DD6F32B6A00F2EF96739FE64',
      1798188000:
          'DE13D3DE223BD556-937E65689A51F882F82C052F7911156FB57154E669754FA5D4221DA485CBE308',
      1798199999:
          '938A0C4C664C406D-5F363D55B9B2D439231F7F50B4186308B757740C6C8E5A319B2C4A2842ECFA18',
    };

    for (final entry in expected.entries) {
      expect(
        EdgeTtsClient.generateSecMsGecV2(unixTimestamp: entry.key),
        entry.value,
        reason: 'Mismatch for timestamp ${entry.key}',
      );
    }
  });

  test('detectSpeechLanguage and resolveLanguageMode classify ID and EN', () {
    expect(
      detectSpeechLanguage('Halo Alvin, agenda rapat hari ini sudah siap.'),
      'id',
    );
    expect(
      detectSpeechLanguage(
        'Good afternoon, all desktop systems are online and ready.',
      ),
      'en',
    );
    expect(resolveLanguageMode('Otomatis · Indonesia / Inggris'), 'auto');
    expect(resolveLanguageMode('Bahasa Indonesia'), 'id');
    expect(resolveLanguageMode('English (US)'), 'en');
  });

  test('all voice profiles support bilingual ID and EN routing cleanly', () {
    expect(kNovaVoices.where((v) => v.isMale).length, greaterThanOrEqualTo(4));
    expect(kNovaVoices.where((v) => !v.isMale).length, greaterThanOrEqualTo(3));

    for (final v in kNovaVoices) {
      expect(v.edgeVoiceId, isNotEmpty);
      expect(v.edgeVoiceEn, isNotEmpty);
      expect(v.sampleFor('id'), isNotEmpty);
      expect(v.sampleFor('en'), isNotEmpty);
      expect(v.resolveTarget('id', NovaSpeechRate.normal).localLang, 'id-ID');
      expect(
        v.resolveTarget('en', NovaSpeechRate.normal).localLang,
        startsWith('en-'),
      );
    }

    final jarvis = findNovaVoiceProfile('jarvis_ardi');
    expect(
      jarvis.resolveTarget('id', NovaSpeechRate.normal).voice,
      'id-ID-ArdiNeural',
    );
    expect(
      jarvis.resolveTarget('en', NovaSpeechRate.normal).voice,
      'en-GB-RyanNeural',
    );
    expect(jarvis.formatEdgeRate(NovaSpeechRate.lambat), '-16%');
    expect(jarvis.formatEdgeRate(NovaSpeechRate.cepat), '+8%');
    expect(jarvis.formatEdgePitch(), '-10Hz');
    expect(
      jarvis.resolveLanguage('Open the desktop summary please'),
      'en',
    );
    expect(
      jarvis.resolveLanguage(
        'Open the desktop summary please',
        languageMode: 'id',
      ),
      'id',
    );

    final gadis = findNovaVoiceProfile('gadis_id');
    expect(
      gadis.resolveTarget('id', NovaSpeechRate.normal).voice,
      'id-ID-GadisNeural',
    );
    expect(
      gadis.resolveTarget('en', NovaSpeechRate.normal).voice,
      'en-US-AvaMultilingualNeural',
    );
    expect(gadis.isMale, isFalse);

    final brian = findNovaVoiceProfile('brian_multi');
    expect(
      brian.resolveTarget('id', NovaSpeechRate.normal).voice,
      'en-US-BrianMultilingualNeural',
    );
    expect(
      brian.resolveTarget('en', NovaSpeechRate.normal).voice,
      'en-US-BrianMultilingualNeural',
    );
  });

  test('XML escaping and chunk splitting handle Indonesian punctuation', () {
    expect(
      EdgeTtsClient.escapeXml('A & B <C> "D" \'E\''),
      'A &amp; B &lt;C&gt; &quot;D&quot; &apos;E&apos;',
    );
    final longText = List.filled(
      140,
      'Halo Alvin, agenda rapat hari ini siap dibacakan oleh Nova.',
    ).join(' ');
    final chunks = EdgeTtsClient.splitTextByByteLength(longText, maxBytes: 500);
    expect(chunks.length, greaterThan(2));
    for (final c in chunks) {
      expect(c.length, lessThanOrEqualTo(500));
      expect(c.trim(), isNotEmpty);
    }
  });
}
