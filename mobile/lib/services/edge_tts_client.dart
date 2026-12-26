import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

/// Free Microsoft Edge Read Aloud neural TTS client (pure Dart, zero API key).
///
/// Protocol & `Sec-MS-GEC v2` token generation ported directly from
/// `rany2/edge-tts` v7.4.2 (`constants.py`, `drm.py`, `protocol.py`, `communicate.py`).
class EdgeTtsClient {
  EdgeTtsClient._();

  static const String _baseUrl =
      'speech.platform.bing.com/consumer/speech/synthesize/readaloud';
  static const String _trustedClientToken = '6A5AA1D4EAFF4E9FB37E23D68491D6F4';
  static const String _httpsBaseUrl =
      'https://$_baseUrl/edge/v1?TrustedClientToken=$_trustedClientToken';
  static const String _chromiumFullVersion = '143.0.3650.75';
  static const String _chromiumMajorVersion = '143';
  static const String _secMsGecVersion = '2-$_chromiumFullVersion';
  static const int _winEpochSeconds = 11644473600;
  static const int _u32 = 0xFFFFFFFF;

  static double _clockSkewSeconds = 0.0;
  static final Random _rng = Random.secure();

  // FIPS 180-4 & Edge v2 custom SHA-256 constants (ported from edge-tts 7.4.2 drm.py).
  static const List<int> _sha256Initial = [
    0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A,
    0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19,
  ];
  static const List<int> _sha256State = [
    0xFD9FBEA2, 0x91243CE7, 0xBE499094, 0xCD2E1E0A,
    0x6C006F49, 0x04BD35AB, 0xFEB0A7E4, 0x03EFFBD2,
  ];
  static const List<int> _sha256Schedule = [
    0xEB24BF9E, 0x1558691F, 0xA0C09EE2, 0x0CFA32BA,
    0xA622EE8C, 0xD1DD9491, 0xC0DD25A0, 0xF9E70AB6,
    0xF0C31573, 0x7058CE4E, 0x7188E606, 0x00E5AB33,
    0xD258B060, 0x72766564,
  ];
  static const List<int> _sha256RoundConstants = [
    0x428A2F98, 0x71374491, 0xB5C0FBCF, 0xE9B5DBA5,
    0x3956C25B, 0x59F111F1, 0x923F82A4, 0xAB1C5ED5,
    0xD807AA98, 0x12835B01, 0x243185BE, 0x550C7DC3,
    0x72BE5D74, 0x80DEB1FE, 0x9BDC06A7, 0xC19BF174,
    0xE49B69C1, 0xEFBE4786, 0x0FC19DC6, 0x240CA1CC,
    0x2DE92C6F, 0x4A7484AA, 0x5CB0A9DC, 0x76F988DA,
    0x983E5152, 0xA831C66D, 0xB00327C8, 0xBF597FC7,
    0xC6E00BF3, 0xD5A79147, 0x06CA6351, 0x14292967,
    0x27B70A85, 0x2E1B2138, 0x4D2C6DFC, 0x53380D13,
    0x650A7354, 0x766A0ABB, 0x81C2C92E, 0x92722C85,
    0xA2BFE8A1, 0xA81A664B, 0xC24B8B70, 0xC76C51A3,
    0xD192E819, 0xD6990624, 0xF40E3585, 0x106AA070,
    0x19A4C116, 0x1E376C08, 0x2748774C, 0x34B0BCB5,
    0x391C0CB3, 0x4ED8AA4A, 0x5B9CCA4F, 0x682E6FF3,
    0x748F82EE, 0x78A5636F, 0x84C87814, 0x8CC70208,
    0x90BEFFFA, 0xA4506CEB, 0xBEF9A3F7, 0xC67178F2,
  ];
  static const int _sha256Adjustment = 0xC9DC06A7;
  static const List<int> _sha256BlockConstants = [
    0x428A2F98, 0x71374491, 0xB5C0FBCF, 0xE9B5DBA5,
    0x3956C25B, 0x59F111F1, 0x923F82A4, 0xAB1C5ED5,
    0xD807AA98, 0x12835B01, 0x243185BE, 0x550C7DC3,
    0x72BE5D74, 0x80DEB1FE, _sha256Adjustment, 0xC19BF174,
    0xE49B69C1, 0xEFBE4786, 0x0FC19DC6, 0x240CA1CC,
    0x2DE92C6F, 0x4A7484AA, 0x5CB0A9DC, 0x76F988DA,
    0x983E5152, 0xA831C66D, 0xB00327C8, 0xBF597FC7,
    0xC6E00BF3, 0xD5A79147, 0x06CA6351, 0x14292967,
    0x27B70A85, 0x2E1B2138, 0x4D2C6DFC, 0x53380D13,
    0x650A7354, 0x766A0ABB, 0x81C2C92E, 0x92722C85,
    0xA2BFE8A1, 0xA81A664B, 0xC24B8B70, 0xC76C51A3,
    0xD192E819, 0xD6990624, 0xF40E3585, 0x106AA070,
    0x19A4C116, 0x1E376C08, 0x2748774C, 0x34B0BCB5,
    0x391C0CB3, 0x4ED8AA4A, 0x5B9CCA4F, 0x682E6FF3,
    0x748F82EE, 0x78A5636F, 0x84C87814, 0x8CC70208,
    0x90BEFFFA, 0xA4506CEB, 0xBEF9A3F7, 0xC67178F2,
  ];
  static const int _sha256Sigma0Adjustment = 0x059C0B80;
  static const int _sha256Sigma1Adjustment = 0x000B92C0;

  static const List<(int, int)> _cs64Coefficients = [
    (0xE82E91B1, 0xB32700D0),
    (0x44DE24C6, 0x88DFF51D),
    (0x3BEB65BC, 0x29514038),
    (0xC89C5933, 0xB328CBDF),
    (0x8D1EC211, 0xD405B4D5),
    (0x314EF5D5, 0x26E55F3C),
    (0xE92491B1, 0x607801C6),
    (0xF0A5B9D5, 0x82B2C1FB),
    (0x06064CF3, 0xFA51A3DA),
    (0xDA79FA60, 0x207CC464),
    (0xBED20560, 0x3C3C74F3),
    (0x89F9C9F8, 0xD2D14B61),
    (0x35FA38C6, 0xBB04A2C1),
    (0xCB49E3C6, 0xC5626167),
  ];
  static const int _cs64Factor = 0x82893933;
  static const int _cs64Adjustment0 = 0xF2F90B1A;
  static const int _cs64Adjustment1 = 0x0B1A0000;

  static int _rotr32(int value, int bits) {
    final int v = value & _u32;
    return ((v >>> bits) | (v << (32 - bits))) & _u32;
  }

  static int _rol16(int value) {
    final int v = value & _u32;
    return ((v << 16) | (v >>> 16)) & _u32;
  }

  static int _mul32(int a, int b) {
    final int x = a & _u32;
    final int y = b & _u32;
    final int yLow = y & 0xFFFF;
    final int yHigh = (y >>> 16) & 0xFFFF;
    return (((x * yLow) & _u32) + (((x * yHigh) & 0xFFFF) << 16)) & _u32;
  }

  static int _sigma0(int value) {
    final int v = value & _u32;
    return ((v >>> 7) ^ (v << 25) ^ (v >>> 18) ^ (v << 14) ^ (v >>> 3)) & _u32;
  }

  static int _sigma1(int value) {
    final int v = value & _u32;
    return ((v >>> 17) ^ (v << 15) ^ (v >>> 19) ^ (v << 13) ^ (v >>> 10)) & _u32;
  }

  static void _expandSchedule(List<int> words, [int firstWord = 16]) {
    for (int i = firstWord; i < 64; i++) {
      final int s1 = _sigma1(words[i - 2]);
      final int s0 = _sigma0(words[i - 15]);
      words.add((s1 + words[i - 7] + s0 + words[i - 16]) & _u32);
    }
  }

  static List<int> _sha256Rounds(
    List<int> state,
    List<int> words, [
    int firstRound = 0,
  ]) {
    int a = state[0];
    int b = state[1];
    int c = state[2];
    int d = state[3];
    int e = state[4];
    int f = state[5];
    int g = state[6];
    int h = state[7];
    final List<int> k =
        firstRound == 14 ? _sha256BlockConstants : _sha256RoundConstants;

    for (int i = firstRound; i < 64; i++) {
      final int bigS1 = _rotr32(e, 6) ^ _rotr32(e, 11) ^ _rotr32(e, 25);
      final int ch = (g ^ (e & (f ^ g))) & _u32;
      final int t1 = (h + bigS1 + ch + k[i] + words[i]) & _u32;
      final int bigS0 = _rotr32(a, 2) ^ _rotr32(a, 13) ^ _rotr32(a, 22);
      final int maj = ((a & b) | (c & (a | b))) & _u32;
      final int t2 = (bigS0 + maj) & _u32;
      h = g;
      g = f;
      f = e;
      e = (d + t1) & _u32;
      d = c;
      c = b;
      b = a;
      a = (t1 + t2) & _u32;
    }
    return [a, b, c, d, e, f, g, h];
  }

  static List<int> _sha256Init(Uint8List data) {
    final List<int> words = List<int>.filled(14, 0, growable: true);
    words.add((data[0] << 16) | (data[1] << 8) | data[2]);
    words.add((data[3] << 24) | (data[4] << 16) | (data[5] << 8) | data[6]);
    for (int i = 16; i < 30; i++) {
      int value = _sha256Schedule[i - 16];
      if (i - 2 >= 14) {
        final int s1 = _sigma1(words[i - 2]);
        value += i == 16 ? (s1 ^ _sha256Sigma1Adjustment) : s1;
      }
      if (i - 7 >= 14) {
        value += words[i - 7];
      }
      if (i - 15 >= 14) {
        final int s0 = _sigma0(words[i - 15]);
        value += i == 29 ? (s0 ^ _sha256Sigma0Adjustment) : s0;
      }
      words.add(value & _u32);
    }
    words.add(
      (_sigma1(words[28]) +
              words[23] +
              _sigma0(words[15]) +
              words[14] +
              _sha256Adjustment -
              _sha256RoundConstants[14]) &
          _u32,
    );
    _expandSchedule(words, 31);
    final List<int> working = _sha256Rounds(_sha256State, words, 14);
    return List<int>.generate(
      8,
      (i) => (_sha256Initial[i] + working[i]) & _u32,
    );
  }

  static Uint8List _sha256Digest(Uint8List data) {
    if (data.length < 7) {
      throw ArgumentError('Token salt must contain at least seven bytes');
    }
    final int length = 57 + data.length;
    final int padZeros = (55 - length) % 64;
    final BytesBuilder builder = BytesBuilder(copy: false);
    builder.add(data.sublist(7));
    builder.addByte(0x80);
    builder.add(Uint8List(padZeros));
    final ByteData lenBytes = ByteData(8);
    lenBytes.setUint64(0, length * 8, Endian.big);
    builder.add(lenBytes.buffer.asUint8List());
    final Uint8List padded = builder.takeBytes();

    List<int> state = _sha256Init(data.sublist(0, 7));
    final ByteData view = ByteData.sublistView(padded);
    for (int offset = 0; offset < padded.length; offset += 64) {
      final List<int> words = List<int>.generate(
        16,
        (i) => view.getUint32(offset + i * 4, Endian.big),
        growable: true,
      );
      _expandSchedule(words);
      final List<int> working = _sha256Rounds(state, words);
      state = List<int>.generate(8, (i) => (state[i] + working[i]) & _u32);
    }

    final ByteData out = ByteData(32);
    for (int i = 0; i < 8; i++) {
      out.setUint32(i * 4, state[i], Endian.big);
    }
    return out.buffer.asUint8List();
  }

  static List<int> _wordsLe4Even(Uint8List data) {
    final int rem = (-data.length) % 4;
    final int paddedLen = data.length + rem;
    final Uint8List padded = Uint8List(paddedLen)..setAll(0, data);
    final ByteData view = ByteData.sublistView(padded);
    final List<int> words = List<int>.generate(
      paddedLen ~/ 4,
      (i) => view.getUint32(i * 4, Endian.little),
      growable: true,
    );
    if (words.length.isOdd) {
      words.add(0);
    }
    return words;
  }

  static (int, int) _cs64Digest(Uint8List data, Uint8List digest) {
    final ByteData view = ByteData.sublistView(digest);
    final int keyA = view.getUint32(0, Endian.little) | 1;
    final int keyB = view.getUint32(4, Endian.little) | 1;
    final int factorA = _mul32(keyA, _cs64Factor);
    final int factorB = _mul32(keyB, _cs64Factor);

    final List<int> terms = [];
    final List<int> offsets = [];
    for (int i = 0; i < _cs64Coefficients.length; i++) {
      final (int coeff, int off) = _cs64Coefficients[i];
      terms.add(_mul32(coeff, i.isEven ? factorA : factorB));
      offsets.add(off);
    }

    final Uint8List prefixed = Uint8List(data.length + 1)..setAll(1, data);
    final List<int> dataWords = _wordsLe4Even(prefixed);
    for (int i = 0; i < dataWords.length; i++) {
      final int w = dataWords[i];
      int term = _mul32(w, i.isEven ? keyA : keyB);
      int off = _mul32(_rol16(w), i.isEven ? 0xEF0569FB : 0xC31713DB);
      if (i == 0) {
        term = (term + _mul32(_cs64Adjustment0, factorA)) & _u32;
        off = (off + _cs64Adjustment1) & _u32;
      }
      terms.add(term);
      offsets.add(off);
    }

    int swapAcc = 0;
    int swapLast = 0;
    int state = 0;
    int acc = 0;
    for (int i = 0; i < terms.length; i += 2) {
      final int x = terms[i];
      final int y = terms[i + 1];

      int t = _rol16((offsets[i] + x) & _u32);
      int q = _mul32(t, 0x76F50F34);
      swapAcc = (swapAcc + _mul32(_rol16(q), 0xC3EFEA97) + q) & _u32;

      t = _rol16((offsets[i + 1] + y) & _u32);
      q = _mul32(t, 0x1881CE3C);
      swapLast = (_mul32(_rol16(q), 0x35BD1EC9) + q) & _u32;
      swapAcc = (swapAcc + swapLast) & _u32;

      state = (_mul32(state, keyA) + x) & _u32;
      state = _mul32(_rol16(state), 0xCF98B111);
      state = _mul32(_rol16(state), 0x87085B9F);
      state = _mul32(_rol16(state), 0x12CEB96D);
      state = _mul32(_rol16(state), 0x257E1D83);
      acc = (acc + state) & _u32;

      t = (_mul32(state, keyB) + y) & _u32;
      t = _mul32(_rol16(t), 0xA27416F5);
      t = _mul32(_rol16(t), 0xD38396FF);
      state = _mul32(_rol16(_mul32(_rol16(t), 0x7C932B89)), 0xBFA49F69);
      acc = (acc + state) & _u32;
    }
    return ((swapLast ^ state) & _u32, (swapAcc ^ acc) & _u32);
  }

  static String _toUpperHex(Uint8List bytes) {
    final StringBuffer sb = StringBuffer();
    for (final int b in bytes) {
      sb.write(b.toRadixString(16).padLeft(2, '0'));
    }
    return sb.toString().toUpperCase();
  }

  /// Generates an Edge TTS `Sec-MS-GEC` v2 token (`<16 hex>-<64 hex>`).
  static String generateSecMsGecV2({double? unixTimestamp}) {
    final double base = unixTimestamp ??
        (DateTime.now().toUtc().millisecondsSinceEpoch / 1000.0 +
            _clockSkewSeconds);
    double ticks = base + _winEpochSeconds;
    ticks -= ticks % 300.0;
    // Use exact integer arithmetic: 1 second = 10,000,000 (100-ns ticks).
    final int wholeTicks = ticks.round() * 10000000;
    final Uint8List input = Uint8List.fromList(
      ascii.encode('$wholeTicks$_trustedClientToken'),
    );
    final Uint8List sha = _sha256Digest(input);
    final (int w0, int w1) = _cs64Digest(input, sha);
    final ByteData csBytes = ByteData(8)
      ..setUint32(0, w0, Endian.little)
      ..setUint32(4, w1, Endian.little);
    return '${_toUpperHex(csBytes.buffer.asUint8List())}-${_toUpperHex(sha)}';
  }

  static String _randomHex(int byteLength) {
    final StringBuffer sb = StringBuffer();
    for (int i = 0; i < byteLength; i++) {
      sb.write(_rng.nextInt(256).toRadixString(16).padLeft(2, '0'));
    }
    return sb.toString();
  }

  static String escapeXml(String text) {
    return text
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;')
        .replaceAll("'", '&apos;');
  }

  static String removeIncompatibleChars(String text) {
    final StringBuffer sb = StringBuffer();
    for (final int unit in text.runes) {
      if ((unit >= 0x00 && unit <= 0x08) ||
          (unit >= 0x0B && unit <= 0x0C) ||
          (unit >= 0x0E && unit <= 0x1F)) {
        sb.write(' ');
      } else {
        sb.writeCharCode(unit);
      }
    }
    return sb.toString();
  }

  /// Splits text into UTF-8 chunks <= [maxBytes] on clean word/sentence breaks.
  static List<String> splitTextByByteLength(String text, {int maxBytes = 3200}) {
    final String cleaned = removeIncompatibleChars(text).trim();
    if (cleaned.isEmpty) return const [];
    final List<String> chunks = [];
    String remaining = cleaned;
    while (remaining.isNotEmpty) {
      if (utf8.encode(remaining).length <= maxBytes) {
        chunks.add(remaining);
        break;
      }
      int end = remaining.length;
      while (end > 1 && utf8.encode(remaining.substring(0, end)).length > maxBytes) {
        end -= (end ~/ 8).clamp(1, 256);
      }
      int splitAt = remaining.lastIndexOf(RegExp(r'[.!?;\n]\s*'), end);
      if (splitAt < end ~/ 3) {
        splitAt = remaining.lastIndexOf(' ', end);
      }
      if (splitAt <= 0) splitAt = end;
      final String part = remaining.substring(0, splitAt).trim();
      if (part.isNotEmpty) chunks.add(part);
      remaining = remaining.substring(splitAt).trim();
    }
    return chunks;
  }

  static String _jsUtcDateString() {
    const List<String> days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    const List<String> months = [
      'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
      'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
    ];
    final DateTime now = DateTime.now().toUtc();
    String two(int n) => n.toString().padLeft(2, '0');
    return '${days[now.weekday - 1]} ${months[now.month - 1]} ${two(now.day)} '
        '${now.year} ${two(now.hour)}:${two(now.minute)}:${two(now.second)} '
        'GMT+0000 (Coordinated Universal Time)';
  }

  static void _updateClockSkew(String? dateHdr) {
    if (dateHdr == null || dateHdr.isEmpty) return;
    try {
      final DateTime serverTime = HttpDate.parse(dateHdr).toUtc();
      final double clientNow =
          DateTime.now().toUtc().millisecondsSinceEpoch / 1000.0;
      _clockSkewSeconds = serverTime.millisecondsSinceEpoch / 1000.0 - clientNow;
    } catch (_) {}
  }

  /// Opens the Edge TTS WebSocket preserving HTTP header capitalization.
  ///
  /// Dart's `WebSocket.connect` lowercases header names, which causes
  /// Microsoft's Edge speech gateway to reject the handshake with HTTP 403.
  static Future<WebSocket> _connectWebSocket(Duration timeout) async {
    for (int attempt = 0; attempt < 2; attempt++) {
      final String connId = _randomHex(16);
      final String gec = generateSecMsGecV2();
      final String muid = _randomHex(16).toUpperCase();
      final Uri uri = Uri.parse(
        '$_httpsBaseUrl'
        '&ConnectionId=$connId'
        '&Sec-MS-GEC=$gec'
        '&Sec-MS-GEC-Version=$_secMsGecVersion',
      );
      final String wsKey = base64Encode(
        List<int>.generate(16, (_) => _rng.nextInt(256)),
      );

      final HttpClient client = HttpClient()
        ..autoUncompress = false
        ..connectionTimeout = timeout;
      try {
        final HttpClientRequest req = await client.openUrl('GET', uri);
        req.followRedirects = false;
        req.headers.set('Pragma', 'no-cache', preserveHeaderCase: true);
        req.headers.set('Cache-Control', 'no-cache', preserveHeaderCase: true);
        req.headers.set(
          'Origin',
          'chrome-extension://jdiccldimpdaibmpdkjnbmckianbfold',
          preserveHeaderCase: true,
        );
        req.headers.set('Sec-WebSocket-Version', '13', preserveHeaderCase: true);
        req.headers.set(
          'User-Agent',
          'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/$_chromiumMajorVersion.0.0.0 '
              'Safari/537.36 Edg/$_chromiumMajorVersion.0.0.0',
          preserveHeaderCase: true,
        );
        req.headers.set(
          'Accept-Encoding',
          'gzip, deflate, br, zstd',
          preserveHeaderCase: true,
        );
        req.headers.set(
          'Accept-Language',
          'en-US,en;q=0.9',
          preserveHeaderCase: true,
        );
        req.headers.set('Cookie', 'muid=$muid;', preserveHeaderCase: true);
        req.headers.set('Connection', 'Upgrade', preserveHeaderCase: true);
        req.headers.set('Upgrade', 'websocket', preserveHeaderCase: true);
        req.headers.set('Sec-WebSocket-Key', wsKey, preserveHeaderCase: true);

        final HttpClientResponse resp = await req.close().timeout(timeout);
        if (resp.statusCode == HttpStatus.switchingProtocols &&
            resp.headers.value(HttpHeaders.upgradeHeader)?.toLowerCase() ==
                'websocket') {
          final Socket socket = await resp.detachSocket();
          return WebSocket.fromUpgradedSocket(socket, serverSide: false);
        }

        final String? dateHdr = resp.headers.value(HttpHeaders.dateHeader);
        final int status = resp.statusCode;
        await resp.drain<void>();
        client.close(force: true);

        if (status == HttpStatus.forbidden && attempt == 0) {
          _updateClockSkew(dateHdr);
          continue;
        }
        throw WebSocketException(
          'Edge TTS handshake gagal (HTTP $status).',
        );
      } catch (err) {
        client.close(force: true);
        if (err is WebSocketException) rethrow;
        if (attempt == 1) rethrow;
      }
    }
    throw const WebSocketException('Edge TTS handshake gagal.');
  }

  /// Synthesizes [text] into MP3 bytes using free Microsoft Edge Neural TTS.
  ///
  /// Retries once with a fresh WebSocket when Microsoft's Edge speech backend
  /// drops a turn with empty audio (`0 B`) or a transient socket error.
  static Future<Uint8List> synthesize({
    required String text,
    required String voice,
    String rate = '+0%',
    String pitch = '+0Hz',
    String volume = '+0%',
    Duration timeout = const Duration(seconds: 7),
    int maxAttempts = 2,
  }) async {
    final List<String> chunks = splitTextByByteLength(text);
    if (chunks.isEmpty) return Uint8List(0);

    final int attempts = maxAttempts.clamp(1, 3);
    final BytesBuilder out = BytesBuilder(copy: false);
    for (final String chunk in chunks) {
      final String escaped = escapeXml(chunk);
      Object? lastError;
      StackTrace? lastStack;
      Uint8List? bytes;
      for (int attempt = 1; attempt <= attempts; attempt++) {
        try {
          bytes = await _synthesizeChunk(
            escapedText: escaped,
            voice: voice,
            rate: rate,
            pitch: pitch,
            volume: volume,
            timeout: timeout,
          );
          break;
        } on WebSocketException catch (err, st) {
          lastError = err;
          lastStack = st;
        } on TimeoutException catch (err, st) {
          lastError = err;
          lastStack = st;
        } on SocketException catch (err, st) {
          lastError = err;
          lastStack = st;
        }
        if (attempt < attempts) {
          await Future<void>.delayed(const Duration(milliseconds: 150));
        }
      }
      if (bytes == null || bytes.isEmpty) {
        if (lastError != null && lastStack != null) {
          Error.throwWithStackTrace(lastError, lastStack);
        }
        throw const WebSocketException('Edge TTS tidak mengembalikan audio.');
      }
      out.add(bytes);
    }
    return out.takeBytes();
  }

  static Future<Uint8List> _synthesizeChunk({
    required String escapedText,
    required String voice,
    required String rate,
    required String pitch,
    required String volume,
    required Duration timeout,
  }) async {
    final WebSocket ws = await _connectWebSocket(timeout);

    final BytesBuilder audio = BytesBuilder(copy: false);
    final Completer<void> done = Completer<void>();

    try {
      final String ts = _jsUtcDateString();
      ws.add(
        'X-Timestamp:$ts\r\n'
        'Content-Type:application/json; charset=utf-8\r\n'
        'Path:speech.config\r\n\r\n'
        '{"context":{"synthesis":{"audio":{"metadataoptions":{'
        '"sentenceBoundaryEnabled":"false","wordBoundaryEnabled":"false"'
        '},"outputFormat":"audio-24khz-48kbitrate-mono-mp3"}}}}\r\n',
      );

      final String reqId = _randomHex(16);
      final String ssml =
          "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'>"
          "<voice name='$voice'>"
          "<prosody pitch='$pitch' rate='$rate' volume='$volume'>"
          '$escapedText'
          '</prosody></voice></speak>';
      ws.add(
        'X-RequestId:$reqId\r\n'
        'Content-Type:application/ssml+xml\r\n'
        'X-Timestamp:${ts}Z\r\n'
        'Path:ssml\r\n\r\n'
        '$ssml',
      );

      final StreamSubscription<dynamic> sub = ws.listen(
        (dynamic msg) {
          if (msg is String) {
            if (msg.contains('Path:turn.end')) {
              if (!done.isCompleted) done.complete();
            }
          } else if (msg is List<int>) {
            final Uint8List data =
                msg is Uint8List ? msg : Uint8List.fromList(msg);
            if (data.length < 2) return;
            final int headerLen = (data[0] << 8) | data[1];
            if (headerLen < 2 || headerLen + 2 > data.length) return;
            final String hdr = utf8.decode(
              data.sublist(2, headerLen),
              allowMalformed: true,
            );
            if (!hdr.contains('Path:audio')) return;
            final Uint8List chunk = data.sublist(headerLen + 2);
            if (chunk.isNotEmpty) {
              audio.add(chunk);
            }
          }
        },
        onError: (Object err, StackTrace st) {
          if (!done.isCompleted) done.completeError(err, st);
        },
        onDone: () {
          if (!done.isCompleted) done.complete();
        },
        cancelOnError: true,
      );

      await done.future.timeout(timeout);
      await sub.cancel();
    } finally {
      try {
        await ws.close();
      } catch (_) {}
    }

    final Uint8List bytes = audio.takeBytes();
    if (bytes.isEmpty) {
      throw const WebSocketException('Edge TTS tidak mengembalikan audio.');
    }
    return bytes;
  }
}
