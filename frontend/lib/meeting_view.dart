import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'api_client.dart';
import 'app_theme.dart';
import 'impact_inspector.dart';
import 'project_models.dart';
import 'workspace_controller.dart';

class MeetingView extends StatefulWidget {
  const MeetingView({
    required this.workspace,
    required this.session,
    required this.openImpact,
    super.key,
  });

  final WorkspaceController workspace;
  final DemoSession session;
  final ValueChanged<String> openImpact;

  @override
  State<MeetingView> createState() => _MeetingViewState();
}

class _MeetingViewState extends State<MeetingView> {
  MeetingsPage? _page;
  MeetingDetail? _detail;
  String? _selected;
  String? _listError;
  String? _detailError;
  bool _loading = true;
  bool _loadingDetail = false;
  bool _showDetail = false;
  int _pageRequest = 0;
  int _detailRequest = 0;

  @override
  void initState() {
    super.initState();
    widget.workspace.lastSimulationRun.addListener(_refresh);
    unawaited(_loadPage(1));
  }

  @override
  void dispose() {
    widget.workspace.lastSimulationRun.removeListener(_refresh);
    super.dispose();
  }

  void _refresh() {
    unawaited(_loadPage(_page?.number ?? 1));
    if (_selected case final id?) unawaited(_open(id, reveal: false));
  }

  Future<void> _loadPage(int number) async {
    final request = ++_pageRequest;
    setState(() {
      _loading = true;
      _listError = null;
    });
    try {
      final page = await widget.workspace.loadMeetings(widget.session, number);
      if (mounted && request == _pageRequest) setState(() => _page = page);
    } on ApiFailure catch (error) {
      if (mounted && request == _pageRequest) setState(() => _listError = error.message);
    } finally {
      if (mounted && request == _pageRequest) setState(() => _loading = false);
    }
  }

  Future<void> _open(String id, {bool reveal = true}) async {
    final request = ++_detailRequest;
    setState(() {
      _selected = id;
      _loadingDetail = true;
      _detailError = null;
      if (reveal) _showDetail = true;
    });
    try {
      final detail = await widget.workspace.loadMeeting(widget.session, id);
      if (mounted && request == _detailRequest) setState(() => _detail = detail);
    } on ApiFailure catch (error) {
      if (mounted && request == _detailRequest) setState(() => _detailError = error.message);
    } finally {
      if (mounted && request == _detailRequest) setState(() => _loadingDetail = false);
    }
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      if (constraints.maxWidth < 820) {
        return _showDetail ? _meeting(back: true) : _list();
      }
      return Row(
        children: [
          SizedBox(width: 338, child: _list()),
          const VerticalDivider(width: 1, color: AppTheme.outline),
          Expanded(child: _meeting()),
        ],
      );
    },
  );

  Widget _list() {
    final page = _page;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ListTile(
          title: const Text('Auditoría de reuniones', style: TextStyle(fontWeight: FontWeight.w700)),
          subtitle: page == null ? null : Text('Conversaciones auditadas · ${page.total}'),
          trailing: IconButton(
            tooltip: 'Actualizar auditoría',
            onPressed: _loading ? null : _refresh,
            icon: const Icon(Icons.refresh),
          ),
        ),
        const Divider(height: 1, color: AppTheme.outline),
        Expanded(
          child: _loading
              ? const Center(child: CircularProgressIndicator())
              : _listError != null
              ? _MeetingMessage(text: _listError!, retry: _refresh)
              : page == null || page.items.isEmpty
              ? const _MeetingMessage(text: 'Todavía no hay conversaciones auditadas.')
              : ListView.separated(
                  padding: const EdgeInsets.all(14),
                  itemCount: page.items.length,
                  separatorBuilder: (_, _) => const SizedBox(height: 8),
                  itemBuilder: (context, index) {
                    final item = page.items[index];
                    return Material(
                      color: AppTheme.surface,
                      shape: RoundedRectangleBorder(
                        side: BorderSide(
                          color: item.id == _selected ? AppTheme.primary : AppTheme.outline,
                        ),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      clipBehavior: Clip.antiAlias,
                      child: ListTile(
                        selected: item.id == _selected,
                        title: Text(item.displayTitle),
                        subtitle: Text([
                          item.sourceLabel,
                          impactDate(context, item.occurredAt),
                          if (item.missingCount > 0) 'Ausencias: ${item.missingCount}',
                        ].join(' · ')),
                        trailing: ImpactTag(
                          label: '${item.clarity}/100',
                          color: AppTheme.primary,
                        ),
                        onTap: () => unawaited(_open(item.id)),
                      ),
                    );
                  },
                ),
        ),
        if (page != null && (page.number > 1 || page.hasNext))
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceAround,
            children: [
              IconButton(
                tooltip: 'Página anterior',
                onPressed: _loading || page.number <= 1
                    ? null
                    : () => unawaited(_loadPage(page.number - 1)),
                icon: const Icon(Icons.chevron_left),
              ),
              Text('Página ${page.number}'),
              IconButton(
                tooltip: 'Página siguiente',
                onPressed: _loading || !page.hasNext
                    ? null
                    : () => unawaited(_loadPage(page.number + 1)),
                icon: const Icon(Icons.chevron_right),
              ),
            ],
          ),
      ],
    );
  }

  Widget _meeting({bool back = false}) {
    final detail = _detail;
    final id = _selected;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ListTile(
          leading: back
              ? IconButton(
                  tooltip: 'Volver a las reuniones',
                  onPressed: () => setState(() => _showDetail = false),
                  icon: const Icon(Icons.arrow_back),
                )
              : null,
          title: const Text('Expediente de reunión', style: TextStyle(fontWeight: FontWeight.w700)),
        ),
        const Divider(height: 1, color: AppTheme.outline),
        Expanded(
          child: _loadingDetail
              ? const Center(child: CircularProgressIndicator())
              : _detailError != null
              ? _MeetingMessage(
                  text: _detailError!,
                  retry: id == null ? null : () => unawaited(_open(id)),
                )
              : detail == null
              ? const _MeetingMessage(text: 'Selecciona una conversación para ver su auditoría.')
              : _MeetingReport(detail: detail, openImpact: widget.openImpact),
        ),
      ],
    );
  }
}

class _MeetingReport extends StatelessWidget {
  const _MeetingReport({required this.detail, required this.openImpact});

  final MeetingDetail detail;
  final ValueChanged<String> openImpact;

  @override
  Widget build(BuildContext context) {
    final meeting = detail.summary;
    final textTheme = Theme.of(context).textTheme;
    return ListView(
      key: ValueKey(meeting.id),
      padding: const EdgeInsets.all(18),
      children: [
        Text(meeting.displayTitle, style: textTheme.headlineSmall),
        const SizedBox(height: 4),
        Text(
          '${meeting.sourceLabel} · ${impactDate(context, meeting.occurredAt)}',
          style: const TextStyle(color: AppTheme.muted),
        ),
        _Section(
          title: 'Claridad',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text('${meeting.clarity}/100', style: textTheme.titleLarge),
              const SizedBox(height: 8),
              LinearProgressIndicator(value: meeting.clarity / 100),
              const SizedBox(height: 9),
              Text(
                detail.attendees.isEmpty
                    ? 'Sin asistentes identificados'
                    : 'Asistentes · ${detail.attendees.join(', ')}',
                style: const TextStyle(color: AppTheme.muted),
              ),
            ],
          ),
        ),
        _Section(
          title: 'Resumen técnico ejecutivo',
          child: SelectableText(meeting.executiveSummary),
        ),
        _Section(
          title: 'Responsables ausentes',
          color: detail.absent.isEmpty ? null : AppTheme.danger,
          child: detail.absent.isEmpty
              ? const Text('No se registraron ausencias críticas.')
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (final absent in detail.absent)
                      Padding(
                        padding: const EdgeInsets.symmetric(vertical: 5),
                        child: Text('${absent.name} · ${absent.modules.join(', ')}'),
                      ),
                  ],
                ),
        ),
        _Section(
          title: 'Hallazgos de gobernanza',
          child: detail.smells.isEmpty
              ? const Text('No se detectaron hallazgos de gobernanza.')
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (final smell in detail.smells) ...[
                      const Divider(color: AppTheme.outline),
                      Text(smell.label, style: const TextStyle(color: AppTheme.warning)),
                      const SizedBox(height: 4),
                      SelectableText(smell.quote, style: const TextStyle(fontStyle: FontStyle.italic)),
                      const SizedBox(height: 5),
                      Text(smell.reason, style: const TextStyle(color: AppTheme.muted)),
                    ],
                  ],
                ),
        ),
        if (detail.impacts.isNotEmpty)
          _Section(
            title: 'Impactos relacionados',
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (final impact in detail.impacts)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(impact.title),
                    subtitle: Text([
                      if (impact.moduleId case final id?) id,
                      impact.state.label,
                    ].join(' · ')),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => openImpact(impact.id),
                  ),
              ],
            ),
          ),
      ],
    );
  }
}

class _Section extends StatelessWidget {
  const _Section({required this.title, required this.child, this.color});

  final String title;
  final Widget child;
  final Color? color;

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(top: 13),
    padding: const EdgeInsets.all(14),
    decoration: BoxDecoration(
      color: AppTheme.surface,
      border: Border.all(color: color?.withValues(alpha: 0.55) ?? AppTheme.outline),
      borderRadius: BorderRadius.circular(10),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(title, style: Theme.of(context).textTheme.titleSmall?.copyWith(color: color)),
        const SizedBox(height: 9),
        child,
      ],
    ),
  );
}

class _MeetingMessage extends StatelessWidget {
  const _MeetingMessage({required this.text, this.retry});

  final String text;
  final VoidCallback? retry;

  @override
  Widget build(BuildContext context) => Center(
    child: Padding(
      padding: const EdgeInsets.all(20),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(text, textAlign: TextAlign.center),
          if (retry != null)
            TextButton(onPressed: retry, child: const Text('Reintentar')),
        ],
      ),
    ),
  );
}
