import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'api_client.dart';
import 'app_theme.dart';
import 'impact_inspector.dart';
import 'impact_models.dart';
import 'radar_controller.dart';
import 'workspace_controller.dart';

class RadarView extends StatefulWidget {
  const RadarView({
    required this.workspace,
    required this.session,
    this.initialModule,
    this.initialImpact,
    super.key,
  });

  final WorkspaceController workspace;
  final DemoSession session;
  final String? initialModule;
  final String? initialImpact;

  @override
  State<RadarView> createState() => _RadarViewState();
}

class _RadarViewState extends State<RadarView> {
  late final RadarController _radar;
  bool _showInspector = false;

  @override
  void initState() {
    super.initState();
    _radar = widget.workspace.createRadar(widget.session);
    _radar.moduleId = widget.initialModule;
    _radar.selectedId = widget.initialImpact;
    _showInspector = widget.initialImpact != null;
    widget.workspace.lastSimulationRun.addListener(_refreshList);
    unawaited(_radar.refresh());
  }

  @override
  void dispose() {
    widget.workspace.lastSimulationRun.removeListener(_refreshList);
    _radar.dispose();
    super.dispose();
  }

  void _refreshList() => unawaited(_radar.refreshList());

  void _select(String id) {
    setState(() => _showInspector = true);
    unawaited(_radar.openImpact(id));
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: _radar,
    builder: (context, _) => LayoutBuilder(
      builder: (context, layout) {
        final wide = layout.maxWidth >= 915;
        final list = _ImpactList(
          radar: _radar,
          onSelect: _select,
          latestRun: widget.workspace.lastSimulationRun.value,
        );
        final inspector = _InspectorPane(
          radar: _radar,
          onBack: wide ? null : () => setState(() => _showInspector = false),
        );
        if (!wide) return _showInspector ? inspector : list;
        return Row(
          children: [
            SizedBox(width: 346, child: list),
            const VerticalDivider(width: 1, color: AppTheme.outline),
            Expanded(child: inspector),
          ],
        );
      },
    ),
  );
}

class _ImpactList extends StatelessWidget {
  const _ImpactList({
    required this.radar,
    required this.onSelect,
    required this.latestRun,
  });

  final RadarController radar;
  final ValueChanged<String> onSelect;
  final String? latestRun;

  @override
  Widget build(BuildContext context) {
    final page = radar.page;
    final error = radar.listError;
    final modules = <String>{
      ...radar.modules,
      if (radar.moduleId case final id?) id,
      if (page != null) ...page.items.map((item) => item.moduleId).nonNulls,
    }.toList()..sort();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'Radar de Dependencias',
                      style: Theme.of(context).textTheme.titleLarge?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  IconButton(
                    tooltip: 'Actualizar radar',
                    onPressed: radar.saving || radar.loadingList
                        ? null
                        : () => unawaited(radar.refresh()),
                    icon: const Icon(Icons.refresh),
                  ),
                ],
              ),
              const SizedBox(height: 5),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  _severityChip('Todas', null),
                  _severityChip('Bloqueantes', ImpactSeverity.critical),
                  _severityChip('Advertencias', ImpactSeverity.warning),
                ],
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(child: _stateFilter()),
                  const SizedBox(width: 10),
                  Expanded(child: _moduleFilter(modules)),
                ],
              ),
              if (radar.modulesError != null)
                const Text(
                  'No se pudieron consultar todos los módulos. Actualiza el radar para reintentar.',
                  style: TextStyle(color: AppTheme.warning, fontSize: 12),
                ),
              if (page != null)
                Text(
                  page.total == 1 ? '1 impacto' : '${page.total} impactos',
                  style: const TextStyle(color: AppTheme.muted, fontSize: 12),
                ),
            ],
          ),
        ),
        const Divider(height: 1, color: AppTheme.outline),
        Expanded(
          child: switch ((radar.loadingList, error, page)) {
            (true, _, _) => const Center(
              child: CircularProgressIndicator(semanticsLabel: 'Cargando impactos'),
            ),
            (false, final String message, _) => _RadarMessage(
              text: message,
              retry: () => unawaited(radar.refresh()),
            ),
            (false, _, final ImpactPage result) when result.items.isNotEmpty =>
              ListView.separated(
                key: const PageStorageKey('radar-impact-list'),
                padding: const EdgeInsets.all(16),
                itemCount: result.items.length,
                separatorBuilder: (context, _) => const SizedBox(height: 9),
                itemBuilder: (context, index) {
                  final impact = result.items[index];
                  return _ImpactCard(
                    impact: impact,
                    selected: impact.id == radar.selectedId,
                    fromLatestRun: latestRun != null &&
                        impact.simulationRunId == latestRun &&
                        impact.state.isActive,
                    onTap: radar.saving ? null : () => onSelect(impact.id),
                  );
                },
              ),
            _ => const _RadarMessage(text: 'No hay impactos para estos filtros.'),
          },
        ),
        if (page != null && page.lastPage > 1)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                IconButton(
                  tooltip: 'Página anterior',
                  onPressed: radar.saving || page.number == 1
                      ? null
                      : () => unawaited(radar.changePage(page.number - 1)),
                  icon: const Icon(Icons.chevron_left),
                ),
                Text('Página ${page.number} de ${page.lastPage}'),
                IconButton(
                  tooltip: 'Página siguiente',
                  onPressed: radar.saving || page.number == page.lastPage
                      ? null
                      : () => unawaited(radar.changePage(page.number + 1)),
                  icon: const Icon(Icons.chevron_right),
                ),
              ],
            ),
          ),
      ],
    );
  }

  Widget _severityChip(String label, ImpactSeverity? severity) => ChoiceChip(
    label: Text(label),
    selected: radar.severity == severity,
    showCheckmark: false,
    onSelected: radar.saving
        ? null
        : (_) => unawaited(
            radar.filterBy(
              severity: severity,
              state: radar.stateFilter,
              moduleId: radar.moduleId,
            ),
          ),
  );

  Widget _stateFilter() => DropdownButton<String>(
    isExpanded: true,
    value: radar.stateFilter?.wireValue ?? '',
    onChanged: radar.saving
        ? null
        : (value) => unawaited(
            radar.filterBy(
              severity: radar.severity,
              state: value == null || value.isEmpty ? null : ImpactState.parse(value),
              moduleId: radar.moduleId,
            ),
          ),
    items: [
      const DropdownMenuItem(value: '', child: Text('Estados activos')),
      for (final state in ImpactState.values)
        DropdownMenuItem(value: state.wireValue, child: Text(state.label)),
    ],
  );

  Widget _moduleFilter(List<String> modules) => DropdownButton<String>(
    isExpanded: true,
    value: radar.moduleId ?? '',
    onChanged: radar.saving || modules.isEmpty
        ? null
        : (value) => unawaited(
            radar.filterBy(
              severity: radar.severity,
              state: radar.stateFilter,
              moduleId: value == '' ? null : value,
            ),
          ),
    items: [
      const DropdownMenuItem(value: '', child: Text('Todos los módulos')),
      for (final module in modules)
        DropdownMenuItem(
          value: module,
          child: Text(module, overflow: TextOverflow.ellipsis),
        ),
    ],
  );
}

class _ImpactCard extends StatelessWidget {
  const _ImpactCard({
    required this.impact,
    required this.selected,
    required this.fromLatestRun,
    required this.onTap,
  });

  final ImpactSummary impact;
  final bool selected;
  final bool fromLatestRun;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    selected: selected,
    child: Material(
      color: AppTheme.surface,
      shape: RoundedRectangleBorder(
        side: BorderSide(
          color: fromLatestRun
              ? (impact.severity == ImpactSeverity.critical ? AppTheme.danger : AppTheme.warning)
              : selected
              ? AppTheme.primary
              : AppTheme.outline,
          width: selected || fromLatestRun ? 1.5 : 1,
        ),
        borderRadius: BorderRadius.circular(10),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(13),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Wrap(
                spacing: 6,
                runSpacing: 5,
                children: [
                  ImpactTag.severity(impact.severity),
                  ImpactTag(label: impact.state.label),
                  if (fromLatestRun)
                    const ImpactTag(label: 'Última simulación', color: AppTheme.primary),
                ],
              ),
              const SizedBox(height: 9),
              Text(
                impact.title,
                style: Theme.of(context).textTheme.titleSmall?.copyWith(
                  color: AppTheme.ink,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 5),
              Text(
                [
                  if (impact.moduleId case final module?) module,
                  if (impact.ownerId case final owner?) owner,
                  impactDate(context, impact.observedAt),
                ].join(' · '),
                style: const TextStyle(color: AppTheme.muted),
              ),
              const SizedBox(height: 7),
              Text(
                '${impact.occurrences} ${impact.occurrences == 1 ? 'ocurrencia' : 'ocurrencias'} · ${impact.confidenceLabel}',
                style: const TextStyle(color: AppTheme.muted, fontSize: 12),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}

class _InspectorPane extends StatelessWidget {
  const _InspectorPane({required this.radar, required this.onBack});

  final RadarController radar;
  final VoidCallback? onBack;

  @override
  Widget build(BuildContext context) {
    final detail = radar.detail;
    final id = radar.selectedId;
    final error = radar.detailError;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
          child: Row(
            children: [
              if (onBack != null)
                IconButton(
                  onPressed: onBack,
                  tooltip: 'Volver al radar',
                  icon: const Icon(Icons.arrow_back),
                ),
              Expanded(
                child: Text(
                  'Inspector Forense',
                  style: Theme.of(context).textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ],
          ),
        ),
        const Divider(height: 1, color: AppTheme.outline),
        Expanded(
          child: switch ((radar.loadingDetail, detail, error)) {
            (true, _, _) => const Center(
              child: CircularProgressIndicator(semanticsLabel: 'Cargando evidencia'),
            ),
            (false, _, final String message) => _RadarMessage(
              text: message,
              retry: id == null ? null : () => unawaited(radar.openImpact(id)),
            ),
            (false, final ImpactDetail impact, _) => SingleChildScrollView(
              key: ValueKey(impact.summary.id),
              padding: const EdgeInsets.fromLTRB(18, 20, 18, 28),
              child: ImpactInspector(
                detail: impact,
                saving: radar.saving,
                saveError: radar.saveError,
                onSave: (state) => unawaited(radar.saveState(state)),
              ),
            ),
            _ => const _RadarMessage(
              text: 'Selecciona un impacto para consultar su evidencia y resolverlo.',
            ),
          },
        ),
      ],
    );
  }
}

class _RadarMessage extends StatelessWidget {
  const _RadarMessage({required this.text, this.retry});

  final String text;
  final VoidCallback? retry;

  @override
  Widget build(BuildContext context) => Center(
    child: Padding(
      padding: const EdgeInsets.all(20),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(text, textAlign: TextAlign.center, style: const TextStyle(color: AppTheme.muted)),
          if (retry != null)
            TextButton(onPressed: retry, child: const Text('Reintentar')),
        ],
      ),
    ),
  );
}
