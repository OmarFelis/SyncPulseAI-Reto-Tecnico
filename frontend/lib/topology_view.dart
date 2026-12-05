import 'dart:async';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'api_client.dart';
import 'app_theme.dart';
import 'project_models.dart';
import 'workspace_controller.dart';

class TopologyView extends StatefulWidget {
  const TopologyView({
    required this.workspace,
    required this.session,
    required this.openModule,
    super.key,
  });

  final WorkspaceController workspace;
  final DemoSession session;
  final ValueChanged<String> openModule;

  @override
  State<TopologyView> createState() => _TopologyViewState();
}

class _TopologyViewState extends State<TopologyView> {
  DependencyMap? _graph;
  String? _selected;
  String? _error;
  bool _loading = true;
  int _request = 0;

  @override
  void initState() {
    super.initState();
    widget.workspace.lastSimulationRun.addListener(_refresh);
    _refresh();
  }

  @override
  void dispose() {
    widget.workspace.lastSimulationRun.removeListener(_refresh);
    super.dispose();
  }

  void _refresh() => unawaited(_loadGraph());

  Future<void> _loadGraph() async {
    final request = ++_request;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final graph = await widget.workspace.loadMap(widget.session);
      if (mounted && request == _request) setState(() => _graph = graph);
    } on ApiFailure catch (error) {
      if (mounted && request == _request) setState(() => _error = error.message);
    } finally {
      if (mounted && request == _request) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final graph = _graph;
    final selected = graph?.nodes.where((node) => node.id == _selected).firstOrNull;
    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 14, 18, 24),
      children: [
        Row(
          children: [
            Expanded(child: Text('Mapa topológico', style: Theme.of(context).textTheme.headlineSmall)),
            IconButton(
              tooltip: 'Actualizar mapa',
              onPressed: _loading ? null : _refresh,
              icon: const Icon(Icons.refresh),
            ),
          ],
        ),
        const SizedBox(height: 7),
        const Text(
          'Las flechas van del módulo consumidor a su dependencia.',
          style: TextStyle(color: AppTheme.muted),
        ),
        const SizedBox(height: 10),
        Wrap(
          spacing: 13,
          runSpacing: 6,
          children: [
            for (final health in ModuleHealth.values)
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(Icons.circle, color: _healthColor(health), size: 9),
                  const SizedBox(width: 5),
                  Text(health.label),
                ],
              ),
          ],
        ),
        const SizedBox(height: 10),
        if (_loading)
          const LinearProgressIndicator(semanticsLabel: 'Cargando topología'),
        if (_error case final error?)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 10),
            child: Text(error, style: const TextStyle(color: AppTheme.warning)),
          ),
        if (graph != null && graph.nodes.isNotEmpty)
          _GraphCanvas(
            graph: graph,
            selected: _selected,
            onSelect: (id) => setState(() => _selected = id),
          )
        else if (graph != null)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 28),
            child: Text('Este proyecto todavía no tiene módulos.'),
          ),
        if (graph != null && selected != null)
          _NodeDetails(
            node: selected,
            edges: graph.edges,
            onOpen: () => widget.openModule(selected.id),
          ),
      ],
    );
  }
}

Color _healthColor(ModuleHealth health) => switch (health) {
  ModuleHealth.blocked => AppTheme.danger,
  ModuleHealth.warning => AppTheme.warning,
  ModuleHealth.aligned => AppTheme.success,
};

class _GraphCanvas extends StatelessWidget {
  const _GraphCanvas({required this.graph, required this.selected, required this.onSelect});

  final DependencyMap graph;
  final String? selected;
  final ValueChanged<String> onSelect;

  @override
  Widget build(BuildContext context) {
    final layout = _GraphLayout(graph);
    return DecoratedBox(
      decoration: BoxDecoration(
        color: const Color(0xFF0E1520),
        border: Border.all(color: AppTheme.outline),
        borderRadius: BorderRadius.circular(12),
      ),
      child: SizedBox(
        height: layout.size.height.clamp(335.0, 540.0).toDouble(),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: InteractiveViewer(
            minScale: 1,
            maxScale: 4,
            child: Center(
              child: FittedBox(
                fit: BoxFit.scaleDown,
                child: SizedBox.fromSize(
                  size: layout.size,
                  child: Stack(
                    children: [
                      Positioned.fill(
                        child: CustomPaint(
                          painter: _GraphEdges(layout, graph.edges, selected),
                        ),
                      ),
                      for (final node in graph.nodes)
                        Positioned.fromRect(
                          rect: layout.nodes[node.id]!,
                          child: _NodeCard(
                            node: node,
                            selected: selected == node.id,
                            onTap: () => onSelect(node.id),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _GraphLayout {
  _GraphLayout(DependencyMap graph) {
    final outgoing = <String, List<String>>{
      for (final node in graph.nodes) node.id: [],
    };
    for (final edge in graph.edges) {
      if (outgoing.containsKey(edge.target)) outgoing[edge.source]?.add(edge.target);
    }
    final levels = <String, int>{};
    final remaining = outgoing.keys.toSet();
    // Assign columns from dependencies to consumers. Cycles share a fallback column.
    while (remaining.isNotEmpty) {
      final ready = remaining.where((id) => outgoing[id]!.every(levels.containsKey)).toList();
      if (ready.isEmpty) {
        final fallback = levels.values.fold<int>(0, math.max) + 1;
        for (final id in remaining) {
          levels[id] = fallback;
        }
        break;
      }
      for (final id in ready) {
        final dependencies = outgoing[id]!;
        levels[id] = dependencies.isEmpty
            ? 0
            : dependencies.map((target) => levels[target]!).reduce(math.max) + 1;
      }
      remaining.removeAll(ready);
    }
    final columns = <int, List<String>>{};
    for (final MapEntry(:key, :value) in levels.entries) {
      (columns[value] ??= []).add(key);
    }
    final rightmost = columns.keys.reduce(math.max);
    final rows = columns.values.map((ids) => ids.length).reduce(math.max);
    const margin = 35.0;
    const nodeWidth = 183.0;
    const nodeHeight = 100.0;
    const columnStep = 263.0;
    const rowStep = 143.0;
    size = Size(
      margin * 2 + nodeWidth + rightmost * columnStep,
      margin * 2 + nodeHeight + (rows - 1) * rowStep,
    );
    for (final MapEntry(key: level, value: ids) in columns.entries) {
      for (var i = 0; i < ids.length; i++) {
        nodes[ids[i]] = Rect.fromLTWH(
          margin + (rightmost - level) * columnStep,
          margin + ((rows - ids.length) / 2 + i) * rowStep,
          nodeWidth,
          nodeHeight,
        );
      }
    }
  }

  final nodes = <String, Rect>{};
  late final Size size;
}

class _GraphEdges extends CustomPainter {
  const _GraphEdges(this.layout, this.edges, this.selected);

  final _GraphLayout layout;
  final List<DependencyEdge> edges;
  final String? selected;

  @override
  void paint(Canvas canvas, Size size) {
    final dots = Paint()..color = AppTheme.outline.withValues(alpha: 0.6);
    for (var x = 12.0; x < size.width; x += 20) {
      for (var y = 12.0; y < size.height; y += 20) {
        canvas.drawCircle(Offset(x, y), 0.75, dots);
      }
    }
    for (final edge in edges) {
      final from = layout.nodes[edge.source];
      final to = layout.nodes[edge.target];
      if (from == null || to == null || from == to) continue;
      final highlights = selected == edge.source || selected == edge.target;
      final color = highlights ? AppTheme.primary : AppTheme.muted;
      final stroke = Paint()
        ..color = color
        ..strokeWidth = highlights ? 2.1 : 1.2
        ..style = PaintingStyle.stroke;
      final delta = to.center - from.center;
      final path = Path();
      final Offset end;
      final Offset direction;
      if (delta.dx.abs() > from.width * 2) {
        final start = Offset(from.center.dx, from.top);
        end = Offset(to.center.dx, to.top);
        final lane = math.min(start.dy, end.dy) - 23;
        path
          ..moveTo(start.dx, start.dy)
          ..lineTo(start.dx, lane)
          ..lineTo(end.dx, lane)
          ..lineTo(end.dx, end.dy);
        direction = const Offset(0, 1);
      } else {
        final factor = math.min(
          from.width / 2 / delta.dx.abs(),
          from.height / 2 / delta.dy.abs(),
        );
        final start = from.center + delta * factor;
        end = to.center - delta * factor;
        direction = delta / delta.distance;
        path
          ..moveTo(start.dx, start.dy)
          ..lineTo(end.dx, end.dy);
      }
      canvas.drawPath(path, stroke);
      final base = end - direction * 9;
      final side = Offset(-direction.dy, direction.dx) * 4;
      canvas.drawPath(
        Path()
          ..moveTo(end.dx, end.dy)
          ..lineTo((base + side).dx, (base + side).dy)
          ..lineTo((base - side).dx, (base - side).dy)
          ..close(),
        Paint()..color = color,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _GraphEdges oldDelegate) =>
      oldDelegate.layout != layout || oldDelegate.selected != selected;
}

class _NodeCard extends StatelessWidget {
  const _NodeCard({required this.node, required this.selected, required this.onTap});

  final DependencyNode node;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final color = _healthColor(node.health);
    return Semantics(
      selected: selected,
      child: Material(
        color: Color.alphaBlend(color.withValues(alpha: 0.08), AppTheme.surface),
        shape: RoundedRectangleBorder(
          side: BorderSide(color: color, width: selected || node.health == ModuleHealth.blocked ? 2 : 1),
          borderRadius: BorderRadius.circular(9),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(11),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(node.id, maxLines: 1, overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontWeight: FontWeight.w700)),
                Text(node.health.label, style: TextStyle(color: color)),
                Text(
                  '${node.impactCount} ${node.impactCount == 1 ? 'impacto activo' : 'impactos activos'}',
                  style: const TextStyle(color: AppTheme.muted),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _NodeDetails extends StatelessWidget {
  const _NodeDetails({required this.node, required this.edges, required this.onOpen});

  final DependencyNode node;
  final List<DependencyEdge> edges;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final dependencies = edges.where((edge) => edge.source == node.id).map((edge) => edge.target).toList();
    final consumers = edges.where((edge) => edge.target == node.id).map((edge) => edge.source).toList();
    return Card(
      color: AppTheme.surface,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(node.id, style: Theme.of(context).textTheme.titleMedium),
            Text('Responsable · ${node.ownerId}'),
            if (dependencies.isNotEmpty) Text('Depende de · ${dependencies.join(', ')}'),
            if (consumers.isNotEmpty) Text('Consumidores · ${consumers.join(', ')}'),
            TextButton(onPressed: onOpen, child: const Text('Ver impactos del módulo')),
          ],
        ),
      ),
    );
  }
}
