import 'package:flutter/material.dart';

import '../state/nova_controller.dart';
import '../theme/nova_theme.dart';
import '../widgets/liquid_glass.dart';

/// `05 · Tinjau usulan` (`node 2:18`) approval review screen with Approve/Reject gate.
class ProposalReviewScreen extends StatefulWidget {
  const ProposalReviewScreen({
    super.key,
    required this.controller,
    required this.item,
  });

  final NovaController controller;
  final NovaAttentionItem item;

  @override
  State<ProposalReviewScreen> createState() => _ProposalReviewScreenState();
}

class _ProposalReviewScreenState extends State<ProposalReviewScreen> {
  bool _busy = false;

  Future<void> _decide(bool accept) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await widget.controller.decideProposal(widget.item, accept);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              accept
                  ? 'Usulan disetujui & dikirim untuk diproses.'
                  : 'Usulan ditolak.',
            ),
          ),
        );
        Navigator.of(context).pop();
      }
    } catch (_) {
      if (mounted) {
        setState(() => _busy = false);
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Keputusan belum tersimpan. Coba lagi.')),
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final NovaPalette p = widget.controller.palette;
    final NovaAttentionItem item = widget.item;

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
                        'Tinjau usulan',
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
                    padding: const EdgeInsets.symmetric(vertical: 14),
                    children: [
                      Text(
                        'Perlu Persetujuan',
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w500,
                          color: p.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        item.headline,
                        style: TextStyle(
                          fontSize: 36,
                          height: 1.08,
                          fontWeight: FontWeight.w600,
                          letterSpacing: -1.4,
                          color: p.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        'Nova belum menambahkan apa pun. Periksa rincian dan sumber sebelum menyetujui.',
                        style: TextStyle(
                          fontSize: 14,
                          height: 1.5,
                          color: p.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 18),
                      // Highlighted Preview Card (`Acara Baru`)
                      LiquidGlassSurface(
                        palette: p,
                        borderRadius: 24,
                        highlight: true,
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              item.cardCategoryLabel,
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w500,
                                color: p.textPrimary,
                              ),
                            ),
                            const SizedBox(height: 10),
                            Text(
                              item.detailTitle.isEmpty
                                  ? item.title
                                  : item.detailTitle,
                              style: TextStyle(
                                fontSize: 23,
                                height: 1.12,
                                fontWeight: FontWeight.w600,
                                letterSpacing: -0.92,
                                color: p.textPrimary,
                              ),
                            ),
                            if (item.dateTimeLabel.isNotEmpty) ...[
                              const SizedBox(height: 8),
                              Text(
                                item.dateTimeLabel,
                                style: TextStyle(
                                  fontSize: 14,
                                  height: 1.5,
                                  color: p.textSecondary,
                                ),
                              ),
                            ],
                            const SizedBox(height: 12),
                            NovaDivider(palette: p),
                            const SizedBox(height: 10),
                            Text(
                              item.reminderLabel.isEmpty
                                  ? 'Pengingat: 30 menit sebelum tenggat'
                                  : item.reminderLabel,
                              style: TextStyle(
                                fontSize: 14,
                                color: p.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 16),
                      // Pesan sumber glass card
                      LiquidGlassSurface(
                        palette: p,
                        borderRadius: 24,
                        padding: const EdgeInsets.symmetric(
                          horizontal: 16,
                          vertical: 14,
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Expanded(
                                  child: Text(
                                    'Pesan sumber',
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      fontSize: 17,
                                      fontWeight: FontWeight.w600,
                                      letterSpacing: -0.3,
                                      color: p.textPrimary,
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                Text(
                                  item.origin,
                                  style: TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w500,
                                    color: p.textMuted,
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 10),
                            NovaDivider(palette: p),
                            const SizedBox(height: 10),
                            Text(
                              item.sourceSender.isEmpty
                                  ? item.origin
                                  : item.sourceSender,
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w500,
                                color: p.textMuted,
                              ),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              item.sourceQuote.isEmpty
                                  ? item.title
                                  : '“${item.sourceQuote}”',
                              style: TextStyle(
                                fontSize: 14,
                                height: 1.5,
                                color: p.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
                // Bottom Keputusan
                Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    NovaPrimaryPillButton(
                      label: item.isProposal
                          ? 'Setujui & tambahkan'
                          : 'Tandai selesai',
                      iconKey: item.isProposal ? 'calendar_lg' : 'check_lg',
                      busy: _busy,
                      onTap: () => _decide(true),
                    ),
                    const SizedBox(height: 10),
                    NovaSecondaryPillButton(
                      palette: p,
                      label: 'Tolak usulan',
                      onTap: () => _decide(false),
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
