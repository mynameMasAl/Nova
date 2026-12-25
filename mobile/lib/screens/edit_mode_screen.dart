import 'package:flutter/material.dart';

import '../state/nova_controller.dart';
import '../theme/nova_theme.dart';
import '../widgets/liquid_glass.dart';

/// `07 · Edit mode` (`node 2:26`) editor & creator for personal routines synced with Supabase `modes`.
class EditModeScreen extends StatefulWidget {
  const EditModeScreen({
    super.key,
    required this.controller,
    this.mode,
  });

  final NovaController controller;
  final NovaModeItem? mode;

  @override
  State<EditModeScreen> createState() => _EditModeScreenState();
}

class _EditModeScreenState extends State<EditModeScreen> {
  late final TextEditingController _nameCtrl;
  late String _theme;
  late bool _dnd;
  late String _playlist;
  late bool _readResponses;
  bool _saving = false;

  bool get _isNew => widget.mode == null;

  @override
  void initState() {
    super.initState();
    final NovaModeItem? m = widget.mode;
    _nameCtrl = TextEditingController(text: m?.name ?? 'Fokus belajar');
    _theme = m?.theme ?? 'dark';
    _dnd = m?.dnd ?? true;
    _playlist = m?.playlistLabel ?? 'Fokus malam';
    _readResponses = m?.readResponses ?? false;
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    super.dispose();
  }

  Future<void> _editPlaylistDialog() async {
    final String? res = await showNovaTextInputDialog(
      context: context,
      palette: widget.controller.palette,
      title: 'Playlist YouTube Music',
      subtitle: 'Atur musik yang diputar saat mode ini aktif.',
      initialValue: _playlist,
      hintText: 'Nama playlist atau tautan YouTube Music',
      iconKey: 'music',
      confirmLabel: 'Simpan',
      cancelLabel: 'Batal',
    );
    if (res != null && res.isNotEmpty) {
      setState(() => _playlist = res);
    }
  }

  Future<void> _save() async {
    if (_saving) return;
    final String cleanName = _nameCtrl.text.trim();
    if (cleanName.isEmpty) return;
    setState(() => _saving = true);

    final NovaModeItem updated = (widget.mode ??
            const NovaModeItem(
              id: '',
              name: '',
              theme: 'dark',
              dnd: true,
              playlistLabel: 'Fokus malam',
              isActive: true,
              readResponses: false,
            ))
        .copyWith(
      name: cleanName,
      theme: _theme,
      dnd: _dnd,
      playlistLabel: _playlist,
      readResponses: _readResponses,
      isActive: _isNew ? true : widget.mode!.isActive,
    );

    await widget.controller.saveMode(updated, isNew: _isNew);
    if (mounted) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final NovaPalette p = widget.controller.palette;
    return Scaffold(
      backgroundColor: p.background,
      body: NovaAmbientBackdrop(
        palette: p,
        child: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(24, 4, 24, 8),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // Bilah atas
                SizedBox(
                  height: 48,
                  child: Row(
                    children: [
                      NovaCircleIconButton(
                        palette: p,
                        iconKey: 'back',
                        onTap: () => Navigator.of(context).pop(),
                      ),
                      const SizedBox(width: 10),
                      Text(
                        _isNew ? 'Buat mode' : 'Edit mode',
                        style: TextStyle(
                          fontSize: 15,
                          fontWeight: FontWeight.w600,
                          color: p.textPrimary,
                        ),
                      ),
                    ],
                  ),
                ),
                Expanded(
                  child: ListView(
                    physics: const BouncingScrollPhysics(),
                    padding: const EdgeInsets.symmetric(vertical: 12),
                    children: [
                      Text(
                        _nameCtrl.text.trim().isEmpty
                            ? 'Mode Baru'
                            : _nameCtrl.text.trim(),
                        style: TextStyle(
                          fontSize: 38,
                          height: 1.06,
                          fontWeight: FontWeight.w600,
                          letterSpacing: -1.52,
                          color: p.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        'Pengaturan ini diterapkan ke desktop saat mode diaktifkan.',
                        style: TextStyle(
                          fontSize: 14,
                          height: 1.5,
                          color: p.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 16),
                      Text(
                        'Nama Mode',
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w500,
                          color: p.textMuted,
                        ),
                      ),
                      const SizedBox(height: 6),
                      LiquidGlassSurface(
                        palette: p,
                        borderRadius: 22.5,
                        padding: const EdgeInsets.symmetric(
                          horizontal: 14,
                          vertical: 4,
                        ),
                        child: TextField(
                          controller: _nameCtrl,
                          onChanged: (_) => setState(() {}),
                          style: TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w500,
                            color: p.textPrimary,
                          ),
                          decoration: const InputDecoration(
                            border: InputBorder.none,
                            isDense: true,
                            contentPadding: EdgeInsets.symmetric(vertical: 8),
                          ),
                        ),
                      ),
                      const SizedBox(height: 16),
                      LiquidGlassSurface(
                        palette: p,
                        borderRadius: 24,
                        padding: const EdgeInsets.symmetric(
                          horizontal: 16,
                          vertical: 12,
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Aturan mode',
                              style: TextStyle(
                                fontSize: 17,
                                fontWeight: FontWeight.w600,
                                letterSpacing: -0.3,
                                color: p.textPrimary,
                              ),
                            ),
                            const SizedBox(height: 10),
                            NovaDivider(palette: p),
                            // Tema desktop
                            BouncyTap(
                              onTap: () => setState(
                                () => _theme = _theme == 'dark' ? 'light' : 'dark',
                              ),
                              child: Padding(
                                padding: const EdgeInsets.symmetric(vertical: 11),
                                child: Row(
                                  children: [
                                    NovaIconCircle(
                                      palette: p,
                                      iconKey: _theme == 'dark' ? 'moon' : 'sun',
                                    ),
                                    const SizedBox(width: 12),
                                    Expanded(
                                      child: Column(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.start,
                                        children: [
                                          Text(
                                            'Tema desktop',
                                            style: TextStyle(
                                              fontSize: 14,
                                              fontWeight: FontWeight.w600,
                                              color: p.textPrimary,
                                            ),
                                          ),
                                          Text(
                                            _theme == 'dark' ? 'Gelap' : 'Terang',
                                            style: TextStyle(
                                              fontSize: 12,
                                              color: p.textSecondary,
                                            ),
                                          ),
                                        ],
                                      ),
                                    ),
                                    NovaChevronCircle(palette: p),
                                  ],
                                ),
                              ),
                            ),
                            NovaDivider(palette: p),
                            // Jangan ganggu
                            Padding(
                              padding: const EdgeInsets.symmetric(vertical: 11),
                              child: Row(
                                children: [
                                  NovaIconCircle(palette: p, iconKey: 'bell'),
                                  const SizedBox(width: 12),
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        Text(
                                          'Jangan ganggu',
                                          style: TextStyle(
                                            fontSize: 14,
                                            fontWeight: FontWeight.w600,
                                            color: p.textPrimary,
                                          ),
                                        ),
                                        Text(
                                          _dnd
                                              ? 'Hanya peringatan yang diizinkan'
                                              : 'Semua notifikasi aktif',
                                          style: TextStyle(
                                            fontSize: 12,
                                            color: p.textSecondary,
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                  LiquidToggleSwitch(
                                    value: _dnd,
                                    palette: p,
                                    compact: true,
                                    onChanged: (v) => setState(() => _dnd = v),
                                  ),
                                ],
                              ),
                            ),
                            NovaDivider(palette: p),
                            // Playlist YouTube Music
                            BouncyTap(
                              onTap: _editPlaylistDialog,
                              child: Padding(
                                padding: const EdgeInsets.symmetric(vertical: 11),
                                child: Row(
                                  children: [
                                    NovaIconCircle(palette: p, iconKey: 'music'),
                                    const SizedBox(width: 12),
                                    Expanded(
                                      child: Column(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.start,
                                        children: [
                                          Text(
                                            'Playlist YouTube Music',
                                            style: TextStyle(
                                              fontSize: 14,
                                              fontWeight: FontWeight.w600,
                                              color: p.textPrimary,
                                            ),
                                          ),
                                          Text(
                                            _playlist,
                                            style: TextStyle(
                                              fontSize: 12,
                                              color: p.textSecondary,
                                            ),
                                          ),
                                        ],
                                      ),
                                    ),
                                    NovaChevronCircle(palette: p),
                                  ],
                                ),
                              ),
                            ),
                            NovaDivider(palette: p),
                            // Balasan suara
                            Padding(
                              padding: const EdgeInsets.symmetric(vertical: 11),
                              child: Row(
                                children: [
                                  NovaIconCircle(
                                    palette: p,
                                    iconKey: 'mic_small',
                                  ),
                                  const SizedBox(width: 12),
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        Text(
                                          'Balasan suara',
                                          style: TextStyle(
                                            fontSize: 14,
                                            fontWeight: FontWeight.w600,
                                            color: p.textPrimary,
                                          ),
                                        ),
                                        Text(
                                          'Bacakan respons Nova',
                                          style: TextStyle(
                                            fontSize: 12,
                                            color: p.textSecondary,
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                  LiquidToggleSwitch(
                                    value: _readResponses,
                                    palette: p,
                                    compact: true,
                                    onChanged: (v) =>
                                        setState(() => _readResponses = v),
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
                // Bottom Simpan / Batal
                Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    NovaPrimaryPillButton(
                      label: 'Simpan perubahan',
                      iconKey: 'check_lg',
                      busy: _saving,
                      onTap: _save,
                    ),
                    const SizedBox(height: 9),
                    NovaSecondaryPillButton(
                      palette: p,
                      label: 'Batal',
                      onTap: () => Navigator.of(context).pop(),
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
  }
}
