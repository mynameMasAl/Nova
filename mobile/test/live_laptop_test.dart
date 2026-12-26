import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:nova_mobile/services/live_laptop.dart';

class FakeStore implements LaptopStore {
  int sent = 0;
  int decisions = 0;
  bool connected = true;
  StreamController<LaptopMap>? pushCtrl;
  LaptopMap row = {
    'status': 'done',
    'result': {'reply': 'Selesai'},
  };
  @override
  Future<bool> online() async => connected;
  @override
  Future<void> enqueue(String id, String text) async {
    sent++;
  }

  @override
  Future<LaptopMap?> read([String? id]) async => row;
  @override
  Future<void> decide(String id, bool accept) async {
    decisions++;
    row = {'status': accept ? 'done' : 'cancelled'};
  }

  @override
  Stream<LaptopMap>? watch(String id) => pushCtrl?.stream;

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

LaptopMap call(String id, [String name = 'laptop_command']) => {
  'event_type': 'function_call',
  'name': name,
  'call_id': id,
  'arguments': {'instruction': 'Buka Notepad'},
};
void main() {
  test('Correlate result and suppress duplicates', () async {
    final store = FakeStore();
    final live = LiveLaptop(store, () {});
    final answer = await live.handle(call('a'));
    expect(answer?['call_id'], 'a');
    expect(answer?['result']['message'], 'Selesai');
    expect(await live.handle(call('a')), isNull);
    await live.handle(call('b'));
    await live.handle(call('c', 'laptop_status'));
    expect(store.sent, 1);
    live.close();
    expect(await live.handle(call('d')), isNull);
  });
  test('Offline reports queue, never claims success', () async {
    final store = FakeStore()
      ..connected = false
      ..row = {'status': 'queued'};
    final live = LiveLaptop(store, () {});
    final answer = await live.handle(call('a'));
    expect(answer?['result']['status'], 'queued');
    expect(live.message, contains('mati'));
    live.close();
  });
  test('Only a button decision can authorize the displayed approval', () async {
    final store = FakeStore()
      ..row = {
        'status': 'running',
        'result': {
          'approval': {'id': 'abc', 'summary': 'Buka Notepad?'},
        },
      };
    final live = LiveLaptop(store, () {});
    final pending = live.handle(call('a'));
    await Future<void>.delayed(Duration.zero);
    expect(live.approval, 'abc');
    await live.handle(call('b', 'approve'));
    expect(store.decisions, 0);
    await live.decide(false);
    expect((await pending)?['result']['status'], 'cancelled');
    expect(store.decisions, 1);
    live.close();
  });

  test('Realtime push finishes watch immediately without waiting for poll timer', () async {
    final ctrl = StreamController<LaptopMap>.broadcast();
    final store = FakeStore()
      ..pushCtrl = ctrl
      ..row = {'status': 'queued'};
    final live = LiveLaptop(store, () {});
    final sw = Stopwatch()..start();
    final pending = live.handle(call('rt-1'));
    await Future<void>.delayed(const Duration(milliseconds: 20));
    ctrl.add({
      'status': 'done',
      'result': {'reply': 'Notepad siap'},
    });
    final answer = await pending;
    sw.stop();
    expect(answer?['result']['message'], 'Notepad siap');
    expect(sw.elapsedMilliseconds, lessThan(500));
    await ctrl.close();
    live.close();
  });
}
