import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'app_theme.dart';
import 'simulation_controller.dart';
import 'simulation_models.dart';

class SimulationDrawer extends StatefulWidget {
  const SimulationDrawer({
    required this.controller,
    required this.openRadar,
    super.key,
  });

  final SimulationController controller;
  final VoidCallback openRadar;

  @override
  State<SimulationDrawer> createState() => _SimulationDrawerState();
}

class _SimulationDrawerState extends State<SimulationDrawer> {
  DemoScenario _scenario = DemoScenario.drift;

  @override
  Widget build(BuildContext context) => Drawer(
    width: 405,
    backgroundColor: AppTheme.surface,
    child: SafeArea(
      child: ListenableBuilder(
        listenable: widget.controller,
        builder: (context, _) {
          final controller = widget.controller;
          final run = controller.run;
          return ListView(
            padding: const EdgeInsets.all(17),
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'Consola de simulación',
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                  ),
                  IconButton(
                    tooltip: 'Cerrar consola',
                    onPressed: () => Navigator.pop(context),
                    icon: const Icon(Icons.close),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              for (final option in DemoScenario.values)
                Padding(
                  padding: const EdgeInsets.only(bottom: 7),
                  child: ChoiceChip(
                    label: Text('Escenario ${option.number} · ${option.title}'),
                    selected: _scenario == option,
                    onSelected: controller.canStart
                        ? (_) => setState(() => _scenario = option)
                        : null,
                  ),
                ),
              const SizedBox(height: 10),
              FilledButton.icon(
                onPressed: controller.canStart
                    ? () => unawaited(controller.start(_scenario))
                    : null,
                icon: const Icon(Icons.play_arrow),
                label: Text(
                  controller.submitting
                      ? 'Enviando escenario…'
                      : 'Ejecutar escenario ${_scenario.number}',
                ),
              ),
              if (controller.error case final error?) ...[
                const SizedBox(height: 10),
                Text(error, style: const TextStyle(color: AppTheme.warning)),
                if (controller.tracking) const Text('La consulta se reintentará automáticamente.'),
              ],
              if (controller.paused)
                TextButton(
                  onPressed: controller.submitting ? null : controller.resume,
                  child: const Text('Reanudar seguimiento'),
                ),
              if (run != null) ...[
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 12),
                  child: Divider(color: AppTheme.outline),
                ),
                Text('Telemetría en vivo', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 5),
                SelectableText(
                  run.id,
                  style: const TextStyle(color: AppTheme.muted, fontSize: 12),
                ),
                const SizedBox(height: 6),
                Text(
                  'Escenario ${run.scenario.number} · ${controller.completedCount} de ${run.eventIds.length} eventos finalizados',
                ),
                const SizedBox(height: 8),
                LinearProgressIndicator(
                  value: controller.completedCount / run.eventIds.length,
                  semanticsLabel: 'Eventos finalizados',
                ),
                if (controller.finished) ...[
                  const SizedBox(height: 8),
                  Text(
                    controller.hasFailures ? 'Corrida finalizada con fallos' : 'Corrida completada',
                    style: TextStyle(
                      color: controller.hasFailures ? AppTheme.danger : AppTheme.success,
                    ),
                  ),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton(
                      onPressed: () {
                        Navigator.pop(context);
                        widget.openRadar();
                      },
                      child: const Text('Ver radar'),
                    ),
                  ),
                ],
                for (var i = 0; i < run.eventIds.length; i++)
                  _EventSteps(
                    id: run.eventIds[i],
                    number: i + 1,
                    event: controller.event(run.eventIds[i]),
                  ),
              ],
            ],
          );
        },
      ),
    ),
  );
}

enum _StepState { waiting, active, done, failed, ignored }

class _EventSteps extends StatelessWidget {
  const _EventSteps({required this.id, required this.number, this.event});

  final String id;
  final int number;
  final PipelineTelemetry? event;

  @override
  Widget build(BuildContext context) {
    final telemetry = event;
    final state = telemetry?.state ?? PipelineState.queued;
    final isComplete = state == PipelineState.completed;
    final isFailed = state == PipelineState.failed;
    final ignored = state == PipelineState.ignored;
    final noiseDuration = telemetry?.metrics['noise_filter_ms'];
    final extracted = telemetry?.extracted ?? false;
    final confirmedExtract = extracted || state == PipelineState.crossing || isComplete;
    final extraction = switch (state) {
      PipelineState.ignored => _StepState.ignored,
      PipelineState.extracting => _StepState.active,
      _ when confirmedExtract => _StepState.done,
      PipelineState.failed when telemetry?.extractionStarted == true => _StepState.failed,
      _ => _StepState.waiting,
    };
    final crossing = switch (state) {
      PipelineState.crossing => _StepState.active,
      PipelineState.completed => _StepState.done,
      PipelineState.failed when extracted => _StepState.failed,
      _ => _StepState.waiting,
    };
    final source = switch (telemetry?.source) {
      'CONVERSATION' => 'Conversación',
      'GITHUB' => 'GitHub',
      _ => null,
    };

    return Container(
      margin: const EdgeInsets.only(top: 12),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: AppTheme.background,
        border: Border.all(color: AppTheme.outline),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text([
            'Evento $number',
            if (source != null) source,
            state.label,
          ].join(' · '), style: const TextStyle(fontWeight: FontWeight.w700)),
          const SizedBox(height: 4),
          SelectableText(id, style: const TextStyle(color: AppTheme.muted, fontSize: 12)),
          const SizedBox(height: 8),
          _step('Recepción', _StepState.done, telemetry?.metrics['preprocess_ms']),
          _step('Extracción', extraction, telemetry?.metrics['extract_ms']),
          _step('Cruce', crossing, telemetry?.metrics['cross_ms']),
          _step('Finalización', switch (state) {
            PipelineState.completed => _StepState.done,
            PipelineState.failed => _StepState.failed,
            PipelineState.ignored => _StepState.ignored,
            _ => _StepState.waiting,
          }),
          if (ignored && noiseDuration != null)
            Text('Prefiltro ${noiseDuration.toStringAsFixed(1)} ms'),
          if (isFailed && telemetry?.errorCode != null)
            SelectableText(telemetry!.errorCode!, style: const TextStyle(color: AppTheme.danger)),
          if (isFailed && telemetry?.errorDetail != null)
            SelectableText(telemetry!.errorDetail!),
        ],
      ),
    );
  }

  Widget _step(String name, _StepState state, [num? time]) {
    final (icon, color, label) = switch (state) {
      _StepState.waiting => (Icons.circle_outlined, AppTheme.muted, 'Pendiente'),
      _StepState.active => (Icons.timelapse, AppTheme.primary, 'En curso'),
      _StepState.done => (Icons.check_circle_outline, AppTheme.success, 'Lista'),
      _StepState.failed => (Icons.error_outline, AppTheme.danger, 'Fallida'),
      _StepState.ignored => (Icons.remove_circle_outline, AppTheme.muted, 'Omitida'),
    };
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        children: [
          Icon(icon, color: color, size: 16, semanticLabel: label),
          const SizedBox(width: 8),
          Expanded(child: Text(name)),
          Text(
            time == null ? label : '${time.toStringAsFixed(1)} ms',
            style: TextStyle(color: color, fontSize: 12),
          ),
        ],
      ),
    );
  }
}
