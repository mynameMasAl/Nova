import 'dart:async';
import 'dart:convert';

import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'live_laptop.dart';

/// One call per instance. Only signaling passes through the authenticated proxy.
class LiveVoice {
  LiveVoice(this.onStatus, this.onEnd, void Function() changed) {
    final db = Supabase.instance.client;
    laptop = LiveLaptop(
      LaptopStore(db, db.auth.currentUser?.id ?? ''),
      changed,
    );
  }
  late final LiveLaptop laptop;
  final void Function(String) onStatus;
  final void Function(String) onEnd;
  RTCPeerConnection? _peer;
  RTCDataChannel? _events;
  MediaStream? _mic;
  bool _closed = false;
  bool connectionFailed = false;
  Timer? _connectTimer;

  Future<void> start() async {
    try {
      final mic = await navigator.mediaDevices.getUserMedia({
        'audio': {'echoCancellation': true, 'noiseSuppression': true},
        'video': false,
      });
      if (_closed) {
        await mic.dispose();
        return;
      }
      _mic = mic;
      final peer = await createPeerConnection({'sdpSemantics': 'unified-plan'});
      if (_closed) {
        await peer.close();
        await peer.dispose();
        return;
      }
      _peer = peer;
      peer.onConnectionState = (state) {
        if (_closed) return;
        if (state == RTCPeerConnectionState.RTCPeerConnectionStateConnected) {
          _connectTimer?.cancel();
          onStatus('Live aktif · Silakan bicara');
        } else if (state ==
                RTCPeerConnectionState.RTCPeerConnectionStateFailed ||
            state == RTCPeerConnectionState.RTCPeerConnectionStateClosed) {
          connectionFailed = true;
          onEnd('Sambungan Live terputus.');
        }
      };
      for (final track in mic.getAudioTracks()) {
        await peer.addTrack(track, mic);
      }
      final channel = await peer.createDataChannel(
        'events',
        RTCDataChannelInit(),
      );
      if (_closed) {
        await channel.close();
        return;
      }
      _events = channel;
      channel.onMessage = (message) async {
        if (_closed || message.isBinary) return;
        dynamic event;
        try {
          event = jsonDecode(message.text);
        } on FormatException {
          return;
        }
        if (event is! Map<String, dynamic>) return;
        if (event['event_type'] == 'function_call') {
          final answer = await laptop.handle(event);
          if (!_closed && answer != null) {
            try {
              await channel.send(RTCDataChannelMessage(jsonEncode(answer)));
            } catch (_) {
              if (!_closed) {
                onStatus('Hasil tersedia di Tugas. Sambungan suara terputus.');
              }
            }
          }
          return;
        }
        if (event['event_type'] == 'error' ||
            event['event_type'] == 'interaction.failed' ||
            event['event_type'] == 'interaction.requires_reconnection' ||
            event['event_type'] == 'interaction.completed') {
          onEnd('Sesi Live berakhir.');
        }
      };
      final gathering = Completer<void>();
      peer.onIceGatheringState = (state) {
        if (state == RTCIceGatheringState.RTCIceGatheringStateComplete &&
            !gathering.isCompleted) {
          gathering.complete();
        }
      };
      await peer.setLocalDescription(await peer.createOffer());
      await gathering.future.timeout(
        const Duration(seconds: 2),
        onTimeout: () {},
      );
      final offer = await peer.getLocalDescription();
      if (_closed) return;
      final result = await Supabase.instance.client.functions
          .invoke(
            'ai-proxy',
            body: {
              'action': 'live_webrtc',
              'offer_sdp': offer!.sdp,
              'laptop_commands': true,
            },
          )
          .timeout(const Duration(seconds: 20));
      if (_closed) return;
      _connectTimer = Timer(const Duration(seconds: 15), () {
        if (!_closed) {
          connectionFailed = true;
          onEnd('Koneksi audio Live terlalu lama.');
        }
      });
      await peer.setRemoteDescription(
        RTCSessionDescription(result.data['answer_sdp'] as String, 'answer'),
      );
    } on FunctionException catch (error) {
      connectionFailed = true;
      if (!_closed) {
        onEnd(
          error.status == 429
              ? 'Kuota Gemini Live tercapai. Coba lagi nanti.'
              : 'Server Live belum siap. Periksa sesi masuk dan jaringan.',
        );
      }
    } catch (_) {
      connectionFailed = true;
      if (!_closed) {
        onEnd('Live gagal tersambung. Periksa mikrofon, akun, dan jaringan.');
      }
    }
  }

  Future<void> close() async {
    if (_closed) return;
    _closed = true;
    laptop.close();
    _connectTimer?.cancel();
    final channel = _events;
    final mic = _mic;
    for (final track in mic?.getTracks() ?? <MediaStreamTrack>[]) {
      track.enabled = false;
    }
    try {
      if (channel?.state == RTCDataChannelState.RTCDataChannelOpen) {
        await channel!.send(
          RTCDataChannelMessage('{"event_type":"interaction.cancel"}'),
        );
      }
    } finally {
      await mic?.dispose();
      await _peer?.close();
      await _peer?.dispose();
    }
  }
}
