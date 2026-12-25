import 'dart:async';

import 'package:http/http.dart' as http;
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:xml/xml.dart';

/// One live headline pulled from a free Indonesian news RSS/Atom feed.
class NewsHeadline {
  const NewsHeadline({
    required this.title,
    required this.source,
    required this.feedName,
    this.link,
    this.published,
  });

  final String title;
  final String source;
  final String feedName;
  final String? link;
  final String? published;

  String toPromptLine() => '- [$source] $title';
}

class DailyBriefingResult {
  const DailyBriefingResult({
    required this.title,
    required this.body,
    required this.headlines,
    required this.generatedAt,
    required this.usedAi,
  });

  final String title;
  final String body;
  final List<NewsHeadline> headlines;
  final DateTime generatedAt;
  final bool usedAi;
}

/// Extracts assistant reply text from various Supabase Edge Function response
/// shapes (`text`, `content`, `message.content`, or OpenAI `choices`).
String extractAiReply(dynamic data) {
  if (data == null) return '';
  if (data is String) return data.trim();
  if (data is Map) {
    for (final key in const ['text', 'content', 'reply', 'answer']) {
      final dynamic v = data[key];
      if (v is String && v.trim().isNotEmpty) return v.trim();
    }
    final dynamic message = data['message'];
    if (message is Map) {
      final dynamic c = message['content'];
      if (c is String && c.trim().isNotEmpty) return c.trim();
    }
    final dynamic choices = data['choices'];
    if (choices is List && choices.isNotEmpty) {
      final dynamic first = choices.first;
      if (first is Map) {
        final dynamic msg = first['message'];
        if (msg is Map) {
          final dynamic c = msg['content'];
          if (c is String && c.trim().isNotEmpty) return c.trim();
        }
        final dynamic t = first['text'];
        if (t is String && t.trim().isNotEmpty) return t.trim();
      }
    }
  }
  return '';
}

/// Fetches free Indonesian RSS feeds and asks Gemini (through the Supabase
/// `ai-proxy` Edge Function so API keys stay server-side) to write a concise
/// daily briefing. Falls back to a bullet list of live RSS headlines when AI
/// is unavailable, so the briefing always works while online.
class BriefingService {
  BriefingService({http.Client? client}) : _client = client ?? http.Client();

  final http.Client _client;

  static const List<({String name, String url})> feeds = [
    (
      name: 'Google News Indonesia',
      url: 'https://news.google.com/rss?hl=id&gl=ID&ceid=ID:id',
    ),
    (
      name: 'Google News Teknologi',
      url:
          'https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=id&gl=ID&ceid=ID:id',
    ),
    (name: 'Tempo', url: 'https://rss.tempo.co/nasional'),
    (
      name: 'CNN Indonesia',
      url: 'https://www.cnnindonesia.com/nasional/rss',
    ),
    (name: 'BBC Indonesia', url: 'https://feeds.bbci.co.uk/indonesia/rss.xml'),
    (
      name: 'Antara News',
      url: 'https://www.antaranews.com/rss/terkini.xml',
    ),
  ];

  Future<List<NewsHeadline>> fetchHeadlines({int limit = 10}) async {
    final List<List<NewsHeadline>> batches = await Future.wait(
      feeds.map((feed) => _fetchFeed(feed.name, feed.url)),
    );
    final List<NewsHeadline> result = [];
    final Set<String> seen = <String>{};
    // Round-robin across feeds so one source cannot dominate the briefing.
    for (int round = 0; round < 3 && result.length < limit; round++) {
      for (final batch in batches) {
        if (round >= batch.length) continue;
        final item = batch[round];
        final key = item.title
            .toLowerCase()
            .replaceAll(RegExp(r'\s+'), ' ')
            .trim();
        if (key.isEmpty || !seen.add(key)) continue;
        result.add(item);
        if (result.length >= limit) break;
      }
    }
    return result;
  }

  Future<List<NewsHeadline>> _fetchFeed(String name, String url) async {
    try {
      final resp = await _client
          .get(
            Uri.parse(url),
            headers: const {
              'User-Agent': 'NovaMobile/0.1 (+news briefing)',
              'Accept': 'application/rss+xml, application/xml, text/xml, */*',
            },
          )
          .timeout(const Duration(seconds: 6));
      if (resp.statusCode < 200 || resp.statusCode >= 300) return const [];
      final doc = XmlDocument.parse(resp.body);
      final List<XmlElement> entries = [
        ...doc.findAllElements('item'),
        ...doc.findAllElements('entry'),
      ];
      final List<NewsHeadline> items = [];
      for (final entry in entries) {
        final String title = _clean(
          entry.getElement('title')?.innerText ?? '',
        );
        if (title.isEmpty) continue;
        final String source = _clean(
          entry.getElement('source')?.innerText ?? name,
        );
        String? link;
        final XmlElement? linkEl = entry.getElement('link');
        if (linkEl != null) {
          link = linkEl.innerText.trim().isNotEmpty
              ? linkEl.innerText.trim()
              : linkEl.getAttribute('href');
        }
        final String? published =
            entry.getElement('pubDate')?.innerText.trim() ??
            entry.getElement('published')?.innerText.trim() ??
            entry.getElement('updated')?.innerText.trim();
        items.add(
          NewsHeadline(
            title: title,
            source: source.isEmpty ? name : source,
            feedName: name,
            link: link,
            published: published,
          ),
        );
        if (items.length >= 4) break;
      }
      return items;
    } catch (_) {
      return const [];
    }
  }

  static String _clean(String raw) => raw
      .replaceAll(RegExp(r'<[^>]+>'), ' ')
      .replaceAll('&amp;', '&')
      .replaceAll('&quot;', '"')
      .replaceAll('&#39;', "'")
      .replaceAll(RegExp(r'\s+'), ' ')
      .trim();

  static String _dateLabel(DateTime dt) =>
      '${dt.day.toString().padLeft(2, '0')}/${dt.month.toString().padLeft(2, '0')}/${dt.year}';

  Future<DailyBriefingResult> generate({
    required SupabaseClient db,
    required String userDisplayName,
  }) async {
    final headlines = await fetchHeadlines(limit: 10);
    if (headlines.isEmpty) {
      throw StateError('Tidak dapat mengambil berita terbaru dari internet.');
    }
    final DateTime now = DateTime.now();
    final String apiToday = _dateLabel(now);
    final String rawList = headlines.map((h) => h.toPromptLine()).join('\n');
    String? aiText;
    try {
      final resp = await db.functions
          .invoke(
            'ai-proxy',
            body: {
              'action': 'chat',
              'model': 'gemini-2.5-flash',
              'preferred_provider': 'gemini',
              'system_prompt':
                  'Kamu adalah Nova, asisten pribadi $userDisplayName di Indonesia. '
                  'Susun "Briefing Harian" dalam Bahasa Indonesia yang singkat dan segar: '
                  '3-4 poin (total 70-110 kata) dari judul berita terkini yang diberikan. '
                  'Fokus pada isu terpenting, gunakan bahasa natural, jangan mengarang fakta '
                  'di luar daftar berita, dan langsung mulai dengan ringkasan tanpa salam.',
              'messages': [
                {
                  'role': 'user',
                  'content':
                      'Tanggal hari ini: $apiToday.\n'
                      'Daftar berita terbaru dari RSS Indonesia:\n$rawList',
                },
              ],
            },
          )
          .timeout(const Duration(seconds: 25));
      final dynamic data = resp.data;
      final String extracted = extractAiReply(data);
      if (extracted.isNotEmpty) aiText = extracted;
    } catch (_) {
      // Fallback below keeps the briefing useful even if Gemini/ai-proxy fails.
    }

    final String ai = aiText ?? '';
    final bool usedAi = ai.isNotEmpty;
    final String fallback = [
      'Ringkasan berita terkini ($apiToday):',
      ...headlines.take(5).map((h) => '• ${h.title}'),
    ].join('\n');
    final String body = usedAi ? ai : fallback;
    final String title = usedAi
        ? 'Briefing harian · ${headlines.length} berita terkini'
        : 'Briefing harian · berita terkini';
    return DailyBriefingResult(
      title: title,
      body: body,
      headlines: headlines,
      generatedAt: now,
      usedAi: usedAi,
    );
  }
}
