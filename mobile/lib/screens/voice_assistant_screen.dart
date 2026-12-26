import 'dart:async';

import 'package:flutter/material.dart';
import '../services/live_voice.dart';

import '../state/nova_controller.dart';
import '../theme/nova_theme.dart';
import '../widgets/liquid_glass.dart';

/// `03 · Asisten suara` screen (`node 2:10`) with live waveform orb, transcript card & AI chat/task input.
class VoiceAssistantScreen extends StatefulWidget {
  const VoiceAssistantScreen({super.key, required this.controller});

  final NovaController controller;

  @override
  State<VoiceAssistantScreen> createState() => _VoiceAssistantScreenState();
}

class _VoiceAssistantScreenState extends State<VoiceAssistantScreen>
    with WidgetsBindingObserver {
  LiveVoice? _live;
  bool _freeLive = false;
  bool _freeLiveLoopRunning = false;
  String _liveStatus = '';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused) _endLive();
  }

  bool get _anyLiveActive => _live != null || _freeLive;

  Future<void> _endLive([String status = '']) async {
    final session = _live;
    final bool wasFree = _freeLive;
    final bool quotaHit = status.toLowerCase().contains('kuota');
    if (session != null && (quotaHit || session.connectionFailed) && status.isNotEmpty && mounted) {
      if (quotaHit) widget.controller.recordUsage('gemini_live', rateLimited: true);
      await session.close();
      if (!mounted || _live != session) return;
      setState(() => _live = null);
      _startFreeLive(
        'Beralih ke pengenalan suara Android untuk melanjutkan perintah.',
      );
      return;
    }
    if (session == null && !wasFree) return;
    widget.controller.voiceInterruptEnabled = false;
    setState(() {
      _live = null;
      _freeLive = false;
      _liveStatus = status;
    });
    if (wasFree) {
      unawaited(widget.controller.stopListening());
    }
    if (session != null) {
      unawaited(session.close());
    }
  }

  void _startFreeLive([String initialStatus = '']) {
    if (_freeLive) return;
    widget.controller.voiceInterruptEnabled = true;
    setState(() {
      _typingMode = false;
      _freeLive = true;
      _liveStatus = initialStatus.isNotEmpty
          ? initialStatus
          : 'Live Gratis aktif · Silakan bicara (tanpa kuota Gemini).';
    });
    unawaited(_runFreeLiveLoop());
  }

  Future<void> _runFreeLiveLoop() async {
    if (_freeLiveLoopRunning) return;
    _freeLiveLoopRunning = true;
    try {
      while (mounted && _freeLive) {
        final state = widget.controller.pillState;
        if (state == NovaPillVisualState.thinking || state == NovaPillVisualState.speaking) {
          await Future<void>.delayed(const Duration(milliseconds: 100));
          continue;
        }
        if (mounted) {
          setState(() {
            _liveStatus =
                'Live Gratis · Mendengarkan (Android STT + Edge Neural TTS)…';
          });
        }
        final bool ok = await widget.controller.listenViaAndroidSpeech();
        widget.controller.recordUsage('free_local');
        if (!mounted || !_freeLive) break;
        if (!ok) {
          _endLive('Live Gratis berhenti — periksa izin mikrofon di Pengaturan.');
          break;
        }
        if (mounted) {
          setState(() => _liveStatus = 'Live Gratis · Siap untuk perintah berikutnya…');
        }
        // Short echo guard before re-opening microphone for next turn.
        await Future<void>.delayed(const Duration(milliseconds: 450));
      }
    } finally {
      _freeLiveLoopRunning = false;
    }
  }

  Future<void> _toggleLive() async {
    if (_anyLiveActive) {
      _endLive();
      return;
    }
    final session = LiveVoice(
      (status) {
        if (mounted) setState(() => _liveStatus = status);
      },
      _endLive,
      () {
        if (mounted) setState(() {});
      },
    );
    setState(() {
      _typingMode = false;
      _liveStatus = 'Menghubungkan audio…';
      _live = session;
    });
    await widget.controller.stopListening();
    if (mounted && _live == session) {
      widget.controller.recordUsage('gemini_live');
      await session.start();
    }
  }

  final TextEditingController _textCtrl = TextEditingController();
  bool _typingMode = false;
  bool _sending = false;

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    if (_freeLive) {
      _freeLive = false;
      widget.controller.voiceInterruptEnabled = false;
      unawaited(Future<void>.microtask(widget.controller.stopListening));
    }
    unawaited(_live?.close());
    _textCtrl.dispose();
    super.dispose();
  }

  Future<void> _sendTyped({bool asTaskOnly = false, bool runOnPc = false}) async {
    final String text = _textCtrl.text.trim();
    if (text.isEmpty || _sending) return;
    setState(() => _sending = true);
    _textCtrl.clear();
    if (runOnPc) {
      await widget.controller.executeRemoteCommandAndReply(text);
    } else if (asTaskOnly) {
      await widget.controller.queueDesktopCommand(text);
      await widget.controller.speakText('Tugas $text dicatat ke desktop.');
    } else {
      await widget.controller.processVoiceOrTextPrompt(text);
    }
    if (mounted) {
      setState(() {
        _sending = false;
        _typingMode = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.controller,
      builder: (context, _) {
        final NovaController ctrl = widget.controller;
        final NovaPalette p = ctrl.palette;
        final bool listening = ctrl.voiceListening;

        return Scaffold(
          backgroundColor: p.background,
          body: NovaAmbientBackdrop(
            palette: p,
            child: SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(24, 4, 24, 8),
                child: Column(
                  children: [
                    // Bilah atas: Close button + title + Mendengarkan badge
                    SizedBox(
                      height: 48,
                      child: Row(
                        children: [
                          NovaCircleIconButton(
                            palette: p,
                            iconKey: 'close',
                            onTap: () {
                              _endLive();
                              Navigator.of(context).pop();
                            },
                          ),
                          const SizedBox(width: 10),
                          Text(
                            'Asisten suara',
                            style: TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.w600,
                              color: p.textPrimary,
                            ),
                          ),
                          const Spacer(),
                          NovaStatusBadge(
                            palette: p,
                            label: _freeLive
                                ? 'Live Gratis'
                                : _live != null
                                ? 'Live'
                                : listening
                                ? 'Mendengarkan'
                                : (_typingMode ? 'Mengetik' : 'Siap'),
                            active: true,
                          ),
                        ],
                      ),
                    ),
                    Expanded(
                      child: ListView(
                        physics: const BouncingScrollPhysics(),
                        padding: const EdgeInsets.symmetric(vertical: 16),
                        children: [
                          const SizedBox(height: 8),
                          Center(
                            child: Hero(
                              tag: 'nova-voice-orb',
                              child: NovaBouncyOrb(
                                palette: p,
                                size: 232,
                                showWaveform: true,
                                isListening: listening || !_typingMode,
                                onTap: _anyLiveActive
                                    ? _toggleLive
                                    : ctrl.listenViaAndroidSpeech,
                              ),
                            ),
                          ),
                          const SizedBox(height: 18),
                          Text(
                            _freeLive
                                ? 'Live Gratis'
                                : _live != null
                                ? 'Percakapan Live'
                                : listening
                                ? 'Nova mendengarkan'
                                : 'Bicara ke Nova',
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              fontSize: 28,
                              fontWeight: FontWeight.w600,
                              letterSpacing: -0.6,
                              color: p.textPrimary,
                            ),
                          ),
                          const SizedBox(height: 6),
                          Text(
                            _liveStatus.isNotEmpty
                                ? _liveStatus
                                : 'Ucapkan perintah dalam bahasa Indonesia atau Inggris.',
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              fontSize: 13,
                              color: p.textSecondary,
                            ),
                          ),
                          const SizedBox(height: 20),
                          if (_live case final session?)
                            LiquidGlassSurface(
                              palette: p,
                              borderRadius: 24,
                              padding: const EdgeInsets.all(16),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    'Laptop · ${session.laptop.title.isEmpty ? "Kontrol suara" : session.laptop.title}',
                                    style: TextStyle(
                                      fontSize: 15,
                                      fontWeight: FontWeight.w600,
                                      color: p.textPrimary,
                                    ),
                                  ),
                                  const SizedBox(height: 8),
                                  Text(
                                    session.laptop.message.isEmpty
                                        ? 'Coba ucapkan “Buka Notepad di laptop” atau “Bagaimana status laptop?”'
                                        : session.laptop.message,
                                    style: TextStyle(
                                      fontSize: 14,
                                      height: 1.4,
                                      color: p.textSecondary,
                                    ),
                                  ),
                                  if (session.laptop.approval != null) ...[
                                    const SizedBox(height: 12),
                                    Row(
                                      children: [
                                        Expanded(
                                          child: NovaSecondaryPillButton(
                                            palette: p,
                                            label: 'Tolak',
                                            height: 42,
                                            onTap: () =>
                                                session.laptop.decide(false),
                                          ),
                                        ),
                                        const SizedBox(width: 8),
                                        Expanded(
                                          child: NovaPrimaryPillButton(
                                            label: 'Setujui',
                                            height: 42,
                                            busy: session.laptop.deciding,
                                            onTap: () =>
                                                session.laptop.decide(true),
                                          ),
                                        ),
                                      ],
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          if (_live == null)
                            LiquidGlassSurface(
                              palette: p,
                              borderRadius: 24,
                              padding: const EdgeInsets.all(16),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    'Transkrip Langsung',
                                    style: TextStyle(
                                      fontSize: 12,
                                      fontWeight: FontWeight.w500,
                                      color: p.textPrimary,
                                    ),
                                  ),
                                  const SizedBox(height: 8),
                                  Text(
                                    ctrl.voiceTranscript,
                                    style: TextStyle(
                                      fontSize: 18,
                                      height: 1.4,
                                      fontWeight: FontWeight.w500,
                                      color: p.textPrimary,
                                    ),
                                  ),
                                  if (ctrl.voiceReply.isNotEmpty) ...[
                                    const SizedBox(height: 12),
                                    NovaDivider(palette: p),
                                    const SizedBox(height: 10),
                                    Text(
                                      ctrl.voiceReply,
                                      style: TextStyle(
                                        fontSize: 14,
                                        height: 1.45,
                                        color: p.textSecondary,
                                      ),
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          if (_typingMode) ...[
                            const SizedBox(height: 12),
                            LiquidGlassSurface(
                              palette: p,
                              borderRadius: 22,
                              padding: const EdgeInsets.all(14),
                              child: Column(
                                children: [
                                  TextField(
                                    controller: _textCtrl,
                                    autofocus: true,
                                    style: TextStyle(
                                      fontSize: 14,
                                      color: p.textPrimary,
                                    ),
                                    decoration: InputDecoration(
                                      hintText:
                                          'Contoh: Ringkas agenda hari ini atau catat tugas...',
                                      hintStyle: TextStyle(
                                        color: p.textDim,
                                        fontSize: 13,
                                      ),
                                      border: InputBorder.none,
                                    ),
                                    onSubmitted: (_) => _sendTyped(),
                                  ),
                                  const SizedBox(height: 8),
                                  Row(
                                    children: [
                                      Expanded(
                                        child: NovaSecondaryPillButton(
                                          palette: p,
                                          label: 'Catat ke Desktop',
                                          height: 40,
                                          onTap: () =>
                                              _sendTyped(asTaskOnly: true),
                                        ),
                                      ),
                                      const SizedBox(width: 8),
                                      Expanded(
                                        child: NovaPrimaryPillButton(
                                          label: 'Jalankan di PC',
                                          height: 40,
                                          busy: _sending,
                                          onTap: () => _sendTyped(runOnPc: true),
                                        ),
                                      ),
                                    ],
                                  ),
                                  const SizedBox(height: 8),
                                  NovaSecondaryPillButton(
                                    palette: p,
                                    label: 'Tanya Nova (AI)',
                                    height: 38,
                                    onTap: _sendTyped,
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                    // Bottom Kontrol suara
                    Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (ctrl.pillState == NovaPillVisualState.speaking) ...[
                          NovaSecondaryPillButton(
                            palette: p,
                            label: 'Sela jawaban',
                            onTap: ctrl.interruptAnswer,
                          ),
                          if (!_anyLiveActive) const SizedBox(height: 10),
                        ],
                        if (!_anyLiveActive)
                          NovaPrimaryPillButton(
                            label: listening
                                ? 'Selesai bicara'
                                : 'Mulai bicara',
                            iconKey: listening ? 'stop_voice' : 'mic_orb',
                            onTap: () {
                              if (listening) {
                                Navigator.of(context).pop();
                              } else {
                                ctrl.listenViaAndroidSpeech();
                              }
                            },
                          ),
                        const SizedBox(height: 10),
                        NovaSecondaryPillButton(
                          palette: p,
                          label: !_anyLiveActive
                              ? 'Live View'
                              : 'Akhiri Live View',
                          iconKey: !_anyLiveActive ? 'mic_orb' : 'stop_voice',
                          onTap: _toggleLive,
                        ),
                        if (!_anyLiveActive) const SizedBox(height: 10),
                        if (!_anyLiveActive)
                          NovaSecondaryPillButton(
                            palette: p,
                            label: _typingMode
                                ? 'Sembunyikan papan ketik'
                                : 'Ketik pesan',
                            iconKey: 'keyboard',
                            onTap: () =>
                                setState(() => _typingMode = !_typingMode),
                          ),
                        const SizedBox(height: 8),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}
