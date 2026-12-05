enum DemoScenario {
  drift('DRIFT_AND_BLINDSPOT', 'Desvío y ausencia crítica'),
  duplicate('DUPLICATE_SILENT_WIP', 'Trabajo duplicado'),
  evolution('DEDUP_AND_EVOLUTION', 'Deduplicación y evolución de acuerdos');

  const DemoScenario(this.wireValue, this.title);
  final String wireValue;
  final String title;

  int get number => index + 1;
}

class SimulationRun {
  SimulationRun.fromJson(Map<String, dynamic> json)
    : id = json['run_id'] as String,
      scenario = DemoScenario.values.firstWhere(
        (item) => item.wireValue == json['scenario'],
        orElse: () => throw const FormatException('Escenario desconocido'),
      ),
      eventIds = (json['event_ids'] as List).cast<String>() {
    if (eventIds.isEmpty) throw const FormatException('Simulación sin eventos');
  }

  final String id;
  final DemoScenario scenario;
  final List<String> eventIds;
}

enum PipelineState {
  queued('QUEUED', 'En cola'),
  extracting('EXTRACTING', 'Extrayendo'),
  crossing('CROSSING', 'Cruzando evidencia'),
  completed('COMPLETED', 'Completado'),
  ignored('IGNORED_NOISE', 'Ruido ignorado'),
  failed('FAILED', 'Fallido');

  const PipelineState(this.wireValue, this.label);
  final String wireValue;
  final String label;

  bool get terminal => this == completed || this == ignored || this == failed;
}

class PipelineTelemetry {
  PipelineTelemetry.fromJson(Map<String, dynamic> json)
    : eventId = json['event_id'] as String,
      runId = json['simulation_run_id'] as String?,
      projectId = json['project_id'] as String,
      source = json['source'] as String,
      state = PipelineState.values.firstWhere(
        (item) => item.wireValue == json['state'],
        orElse: () => throw const FormatException('Estado de evento desconocido'),
      ),
      extractionStarted = json['extraction_started_at'] != null,
      extracted = json['extracted_at'] != null,
      metrics = Map<String, num>.from(json['stage_metrics'] as Map),
      errorCode = json['error_code'] as String?,
      errorDetail = json['error_detail'] as String?;

  final String eventId;
  final String? runId;
  final String projectId;
  final String source;
  final PipelineState state;
  final bool extractionStarted;
  final bool extracted;
  final Map<String, num> metrics;
  final String? errorCode;
  final String? errorDetail;
}
