import 'package:material_ui/material_ui.dart';

import 'app_theme.dart';
import 'impact_models.dart';

class ImpactInspector extends StatefulWidget {
  const ImpactInspector({
    required this.detail,
    required this.saving,
    required this.onSave,
    this.saveError,
    super.key,
  });

  final ImpactDetail detail;
  final bool saving;
  final String? saveError;
  final ValueChanged<ImpactState> onSave;

  @override
  State<ImpactInspector> createState() => _ImpactInspectorState();
}

class _ImpactInspectorState extends State<ImpactInspector> {
  int? _occurrenceIndex;

  Future<void> _confirmClose(ImpactState state) async {
    final aligned = state == ImpactState.aligned;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(aligned ? '¿Marcar como alineado?' : '¿Descartar este impacto?'),
        content: const Text(
          'El impacto saldrá del radar activo y podrás consultarlo con su nuevo estado.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(aligned ? 'Marcar alineado' : 'Descartar'),
          ),
        ],
      ),
    );
    if (mounted && confirmed == true) widget.onSave(state);
  }

  @override
  Widget build(BuildContext context) {
    final detail = widget.detail;
    final summary = detail.summary;
    final theme = Theme.of(context).textTheme;
    final history = detail.timeline;
    final index = _occurrenceIndex;
    final occurrence = index != null && index < history.length
        ? history[index]
        : null;
    final origin = occurrence?.origin ?? detail.origin;
    final affected = occurrence == null
        ? detail.affected
        : occurrence.affected;
    // In a drift, keep the agreement on the left regardless of event order.
    final sides =
        origin.isCode && affected != null && affected.domain == 'CONVERSATION'
        ? [affected, origin]
        : [origin, if (affected != null) affected];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          summary.title,
          style: theme.titleLarge?.copyWith(fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 10),
        Wrap(
          spacing: 7,
          runSpacing: 7,
          children: [
            ImpactTag.severity(summary.severity),
            ImpactTag(label: summary.state.label),
            if (summary.moduleId case final moduleId?) ImpactTag(label: moduleId),
            ImpactTag(label: summary.confidenceLabel),
          ],
        ),
        if (summary.state.isActive) ...[
          const SizedBox(height: 14),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              FilledButton(
                onPressed: widget.saving
                    ? null
                    : () => _confirmClose(ImpactState.aligned),
                child: const Text('Marcar alineado'),
              ),
              if (summary.state == ImpactState.open)
                OutlinedButton(
                  onPressed: widget.saving
                      ? null
                      : () => widget.onSave(ImpactState.acknowledged),
                  child: const Text('En seguimiento'),
                ),
              TextButton(
                style: TextButton.styleFrom(foregroundColor: AppTheme.danger),
                onPressed: widget.saving
                    ? null
                    : () => _confirmClose(ImpactState.dismissed),
                child: const Text('Descartar'),
              ),
            ],
          ),
        ],
        if (widget.saving) ...[
          const SizedBox(height: 10),
          const LinearProgressIndicator(semanticsLabel: 'Guardando estado'),
        ],
        if (widget.saveError case final error?) ...[
          const SizedBox(height: 10),
          Text(error, style: const TextStyle(color: AppTheme.warning)),
        ],
        if (detail.resolvedAt case final date?) ...[
          const SizedBox(height: 10),
          Text(
            [
              impactDate(context, date),
              if (detail.resolvedBy case final member?) 'Por $member',
            ].join(' · '),
            style: const TextStyle(color: AppTheme.muted),
          ),
        ],
        const SizedBox(height: 18),
        DecoratedBox(
          decoration: BoxDecoration(
            color: AppTheme.primarySurface,
            borderRadius: BorderRadius.circular(12),
          ),
          child: Padding(
            padding: const EdgeInsets.all(15),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  'Recomendación',
                  style: theme.titleSmall?.copyWith(color: AppTheme.primary),
                ),
                const SizedBox(height: 7),
                SelectableText(detail.recommendation),
              ],
            ),
          ),
        ),
        const SizedBox(height: 20),
        Wrap(
          spacing: 10,
          runSpacing: 4,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Text('Evidencia', style: theme.titleMedium),
            if (history.length > 1)
              DropdownButton<int>(
                value: occurrence == null ? -1 : index,
                onChanged: (value) {
                  if (value != null) {
                    setState(() => _occurrenceIndex = value == -1 ? null : value);
                  }
                },
                items: [
                  const DropdownMenuItem(value: -1, child: Text('Comparación inicial')),
                  for (var i = 0; i < history.length; i++)
                    DropdownMenuItem(
                      value: i,
                      child: Text('Evidencia ${i + 1} · ${impactDate(context, history[i].occurredAt)}'),
                    ),
                ],
              ),
          ],
        ),
        const SizedBox(height: 8),
        LayoutBuilder(
          builder: (context, constraints) {
            final cards = [
              for (final side in sides) _EvidenceCard(evidence: side),
            ];
            if (cards.length == 2 && constraints.maxWidth >= 525) {
              return Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(child: cards.first),
                  const SizedBox(width: 12),
                  Expanded(child: cards.last),
                ],
              );
            }
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                cards.first,
                if (cards.length == 2) ...[const SizedBox(height: 12), cards.last],
              ],
            );
          },
        ),
      ],
    );
  }
}

class _EvidenceCard extends StatelessWidget {
  const _EvidenceCard({required this.evidence});

  final ImpactEvidence evidence;

  @override
  Widget build(BuildContext context) {
    final quote = evidence.quote;
    final label = switch (evidence.domain) {
      'CODE' => 'Evidencia en código',
      'CONVERSATION' => 'Evidencia conversacional',
      _ => 'Parte afectada',
    };
    return Container(
      padding: const EdgeInsets.all(13),
      decoration: BoxDecoration(
        color: AppTheme.surface,
        border: Border.all(color: AppTheme.outline),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(
                evidence.isCode ? Icons.code : Icons.chat_bubble_outline,
                size: 18,
                color: AppTheme.primary,
              ),
              const SizedBox(width: 8),
              Expanded(child: Text(label, style: Theme.of(context).textTheme.titleSmall)),
            ],
          ),
          const SizedBox(height: 7),
          for (final value in [
            evidence.filename,
            evidence.moduleId,
            evidence.ownerName,
            evidence.refId,
          ].nonNulls)
            Padding(
              padding: const EdgeInsets.only(bottom: 4),
              child: SelectableText(
                value,
                style: const TextStyle(color: AppTheme.muted, fontSize: 12),
              ),
            ),
          const SizedBox(height: 7),
          if (quote == null || quote.isEmpty)
            const Text(
              'Sin cita literal registrada.',
              style: TextStyle(color: AppTheme.muted),
            )
          else
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: AppTheme.background,
                borderRadius: BorderRadius.circular(8),
              ),
              child: evidence.isCode
                  ? _DiffText(quote: quote)
                  : SelectableText(quote, style: const TextStyle(height: 1.45)),
            ),
        ],
      ),
    );
  }
}

class _DiffText extends StatelessWidget {
  const _DiffText({required this.quote});

  final String quote;

  @override
  Widget build(BuildContext context) {
    final lines = quote.split('\n');
    return SelectableText.rich(
      TextSpan(
        style: const TextStyle(fontFamily: 'monospace', fontSize: 13, height: 1.5),
        children: [
          for (var i = 0; i < lines.length; i++)
            TextSpan(
              text: i == lines.length - 1 ? lines[i] : '${lines[i]}\n',
              style: _lineStyle(lines[i]),
            ),
        ],
      ),
    );
  }

  TextStyle? _lineStyle(String line) {
    if (line.startsWith('@@') || line.startsWith('+++ ') || line.startsWith('--- ')) {
      return const TextStyle(color: AppTheme.primary);
    }
    if (line.startsWith('+')) {
      return const TextStyle(color: AppTheme.success, backgroundColor: Color(0xFF14332D));
    }
    if (line.startsWith('-')) {
      return const TextStyle(color: AppTheme.danger, backgroundColor: Color(0xFF402329));
    }
    return null;
  }
}

class ImpactTag extends StatelessWidget {
  const ImpactTag({required this.label, this.color = AppTheme.muted, super.key});

  ImpactTag.severity(ImpactSeverity severity, {super.key})
    : label = severity.label,
      color = severity == ImpactSeverity.critical ? AppTheme.danger : AppTheme.warning;

  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: color.withValues(alpha: 0.09),
      border: Border.all(color: color.withValues(alpha: 0.35)),
      borderRadius: BorderRadius.circular(6),
    ),
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 4),
      child: Text(label, style: TextStyle(color: color, fontSize: 12)),
    ),
  );
}

String impactDate(BuildContext context, DateTime date) =>
    MaterialLocalizations.of(context).formatCompactDate(date.toLocal());
