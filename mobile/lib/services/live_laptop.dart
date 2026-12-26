import 'dart:async';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:uuid/uuid.dart';

typedef LaptopMap = Map<String, dynamic>;

class LaptopStore {
  LaptopStore(this.db, this.owner);
  final SupabaseClient db;
  final String owner;

  void checkAccount() {
    if (db.auth.currentUser?.id != owner) throw StateError('Akun berubah');
  }

  Future<bool> online() async {
    checkAccount();
    return await db.rpc('nova_laptop_online') == true;
  }

  Future<void> enqueue(String id, String text) async {
    checkAccount();
    await db.from('jobs').insert({
      'id': id,
      'user_id': owner,
      'kind': 'mobile_live_v1',
      'input': {'title': text},
      'status': 'queued',
    });
  }

  Future<LaptopMap?> read([String? id]) async {
    checkAccount();
    var query = db
        .from('jobs')
        .select('id,input,status,result,error')
        .eq('user_id', owner)
        .eq('kind', 'mobile_live_v1');
    if (id != null) query = query.eq('id', id);
    return await query
        .order('created_at', ascending: false)
        .limit(1)
        .maybeSingle();
  }

  Future<void> decide(String id, bool accept) async {
    checkAccount();
    final now = DateTime.now().toUtc().toIso8601String();
    await db
        .from('approvals')
        .update({'status': accept ? 'approved' : 'rejected', 'decided_at': now})
        .eq('user_id', owner)
        .eq('id', id)
        .eq('status', 'pending')
        .gt('expires_at', now)
        .select('id')
        .single();
  }

  /// Streams real-time row updates for a single owned `mobile_live_v1` job.
  Stream<LaptopMap>? watch(String id) {
    checkAccount();
    late final StreamController<LaptopMap> ctrl;
    RealtimeChannel? channel;
    ctrl = StreamController<LaptopMap>(
      onCancel: () {
        final ch = channel;
        channel = null;
        if (ch != null) unawaited(db.removeChannel(ch));
      },
    );
    channel = db
        .channel('mobile-live-laptop-$id')
        .onPostgresChanges(
          event: PostgresChangeEvent.update,
          schema: 'public',
          table: 'jobs',
          filter: PostgresChangeFilter(
            type: PostgresChangeFilterType.eq,
            column: 'id',
            value: id,
          ),
          callback: (payload) {
            final row = Map<String, dynamic>.from(payload.newRecord);
            if (row['user_id'] == owner &&
                db.auth.currentUser?.id == owner &&
                !ctrl.isClosed) {
              ctrl.add(row);
            }
          },
        )
        .subscribe();
    return ctrl.stream;
  }
}

/// Only the approval buttons can decide. The voice model receives no approval IDs.
class LiveLaptop {
  LiveLaptop(this.store, this.changed);
  final LaptopStore store;
  final void Function() changed;
  final Set<String> _seen = {};
  final Map<String, DateTime> _recent = {};
  bool _closed = false;
  bool deciding = false;
  String title = '';
  String message = '';
  String? approval;
  String? _job;
  int _revision = 0;
  bool _busy = false;

  void close() {
    _closed = true;
  }

  void _show(String text, [String? id]) {
    if (_closed || (message == text && approval == id)) return;
    message = text;
    approval = id;
    changed();
  }

  Future<void> decide(bool accept) async {
    final id = approval;
    if (_closed || deciding || id == null) return;
    deciding = true;
    changed();
    try {
      await store.decide(id, accept);
      if (approval == id) {
        _show(accept ? 'Izin dikirim ke laptop.' : 'Penolakan dikirim.');
      }
    } catch (_) {
      if (approval == id) {
        _show('Keputusan belum terkonfirmasi. Periksa menu Tugas.');
      }
    } finally {
      deciding = false;
      if (!_closed) changed();
    }
  }

  LaptopMap _describe(LaptopMap? row, bool? online) {
    final data = row?['result'];
    final result = data is Map ? data : const {};
    final status = row?['status'];
    final prompt = result['approval'];
    final waiting = status == 'running' && prompt is Map;
    final String text = switch (status) {
      'done' => result['reply']?.toString() ?? 'Tugas selesai.',
      'failed' ||
      'cancelled' => row?['error']?.toString() ?? 'Tugas tidak selesai.',
      'queued' when online == false =>
        'Koneksi terputus. Laptop mungkin mati. Perintah mengantre sampai tersambung kembali.',
      'queued' => 'Perintah mengantre di laptop.',
      'running' when waiting => prompt['summary'].toString(),
      'running' => 'Laptop sedang mengerjakan perintah.',
      _ => online == true ? 'Laptop terhubung.' : 'Laptop tidak terhubung.',
    };
    return {
      'status': waiting ? 'approval_required' : status ?? 'no_job',
      'message': text,
      'online': ?online,
    };
  }

  Future<LaptopMap> _watch(String id, bool? online, int revision) async {
    var errors = 0;
    final List<LaptopMap> pushQueue = [];
    Completer<void>? wake;
    StreamSubscription<LaptopMap>? sub;
    try {
      sub = store.watch(id)?.listen((row) {
        pushQueue.add(row);
        final w = wake;
        if (w != null && !w.isCompleted) w.complete();
      });
    } catch (_) {}
    try {
      while (!_closed && revision == _revision) {
        try {
          final LaptopMap? row = pushQueue.isNotEmpty
              ? pushQueue.removeAt(0)
              : await store.read(id);
          if (_closed || revision != _revision) break;
          if (row == null) throw StateError('Perintah tidak ditemukan');
          final result = _describe(row, online);
          final pending = result['status'] == 'approval_required';
          _show(
            result['message'],
            pending ? row['result']['approval']['id'] as String : null,
          );
          if (const ['done', 'failed', 'cancelled'].contains(result['status'])) {
            return result;
          }
          errors = 0;
        } catch (_) {
          if (++errors >= 4) {
            _show('Koneksi terputus. Cek hasil di Tugas sebelum mengulang.');
            return {'status': 'unknown', 'message': message};
          }
        }
        if (pushQueue.isNotEmpty) continue;
        wake = Completer<void>();
        await Future.any<void>([
          wake.future,
          Future<void>.delayed(
            Duration(milliseconds: online == false ? 3000 : 700),
          ),
        ]);
        wake = null;
      }
      return {'status': 'closed'};
    } finally {
      await sub?.cancel();
    }
  }

  Future<LaptopMap> _run(String instruction) async {
    final key = instruction
        .toLowerCase()
        .replaceAll(RegExp(r'[\s.!?]+'), ' ')
        .trim();
    final now = DateTime.now();
    _recent.removeWhere((_, time) => now.difference(time).inSeconds >= 20);
    if (_busy || _recent.containsKey(key)) {
      return {
        'status': 'already_pending',
        'message': 'Jangan kirim ulang. Periksa laptop_status.',
      };
    }
    _recent[key] = now;
    _busy = true;
    final revision = ++_revision;
    final id = const Uuid().v4();
    _job = id;
    title = instruction;
    _show('Mengirim perintah ke laptop…');
    try {
      await store.enqueue(id, instruction);
      if (_closed) return {'status': 'closed'};
      bool? online;
      try {
        online = await store.online().timeout(const Duration(seconds: 3));
      } catch (_) {}
      if (_closed) return {'status': 'closed'};
      if (online == false) {
        final queued = _describe({'status': 'queued'}, false);
        _show(queued['message']);
        unawaited(_watch(id, false, revision));
        return queued;
      }
      return await _watch(id, online, revision);
    } finally {
      _busy = false;
    }
  }

  Future<LaptopMap?> handle(LaptopMap event) async {
    final name = event['name'];
    final id = event['call_id'];
    if (_closed ||
        event['event_type'] != 'function_call' ||
        id is! String ||
        id.isEmpty ||
        !_seen.add(id)) {
      return null;
    }
    LaptopMap result;
    try {
      final args = event['arguments'];
      final raw = args is Map ? args['instruction'] : null;
      if (name == 'laptop_status') {
        final online = await store.online();
        final row = await store.read(_job);
        result = _describe(row, online);
        if (!_closed && !_busy && row != null && _job == null) {
          _job = row['id'];
          title = row['input']['title'];
          _show(result['message']);
          if (row['status'] == 'running' || row['status'] == 'queued') {
            unawaited(_watch(_job!, online, ++_revision));
          }
        }
      } else if (name == 'laptop_command' &&
          raw is String &&
          raw.trim().isNotEmpty &&
          raw.length <= 600) {
        result = await _run(raw.trim());
      } else {
        result = {'status': 'invalid', 'message': 'Perintah tidak valid.'};
      }
    } catch (_) {
      result = {
        'status': 'unknown',
        'message': 'Status belum pasti. Periksa Tugas sebelum mengulangi.',
      };
      if (!_busy) _show(result['message']);
    }
    if (_closed) return null;
    return {
      'event_type': 'function_result',
      'name': name,
      'call_id': id,
      'is_error': const [
        'failed',
        'unknown',
        'invalid',
      ].contains(result['status']),
      'result': result,
    };
  }
}
