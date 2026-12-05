enum ImpactSeverity {
  critical('CRITICAL_BLOCKER', 'Bloqueante'),
  warning('WARNING', 'Advertencia');

  const ImpactSeverity(this.wireValue, this.label);

  final String wireValue;
  final String label;

  static ImpactSeverity parse(String value) => switch (value) {
    'CRITICAL_BLOCKER' => critical,
    'WARNING' => warning,
    _ => throw FormatException('Severidad de impacto desconocida: $value'),
  };
}

enum ImpactState {
  open('OPEN', 'Abierto'),
  acknowledged('ACKNOWLEDGED', 'En seguimiento'),
  aligned('RESOLVED_ALIGNED', 'Alineado'),
  dismissed('DISMISSED_FALSE_POSITIVE', 'Descartado');

  const ImpactState(this.wireValue, this.label);

  final String wireValue;
  final String label;

  bool get isActive => this == open || this == acknowledged;

  static ImpactState parse(String value) => switch (value) {
    'OPEN' => open,
    'ACKNOWLEDGED' => acknowledged,
    'RESOLVED_ALIGNED' => aligned,
    'DISMISSED_FALSE_POSITIVE' => dismissed,
    _ => throw FormatException('Estado de impacto desconocido: $value'),
  };
}

String impactCategoryLabel(String category) => switch (category) {
  'SPEC_CODE_DRIFT' => 'Desvío entre acuerdo y código',
  'CASCADING_IMPACT' => 'Impacto en cascada',
  'DUPLICATE_WORK' => 'Trabajo duplicado',
  'GOVERNANCE_GAP' => 'Punto ciego de gobernanza',
  _ => category,
};

class ImpactSummary {
  ImpactSummary.fromJson(Map<String, dynamic> json)
    : id = json['id'] as String,
      category = json['impact_category'] as String,
      severity = ImpactSeverity.parse(json['severity'] as String),
      state = ImpactState.parse(json['resolution_state'] as String),
      confidence = (json['confidence_score'] as num).toDouble(),
      moduleId = json['target_module_id'] as String?,
      ownerId = json['owner_member_id'] as String?,
      simulationRunId = json['simulation_run_id'] as String?,
      occurrences = json['occurrence_count'] as int,
      observedAt = DateTime.parse(
        (json['latest_evidence_at'] ?? json['occurred_at']) as String,
      );

  final String id;
  final String category;
  final ImpactSeverity severity;
  final ImpactState state;
  final double confidence;
  final String? moduleId;
  final String? ownerId;
  final String? simulationRunId;
  final int occurrences;
  final DateTime observedAt;

  String get title => impactCategoryLabel(category);
  String get confidenceLabel => '${(confidence * 100).round()} % de certeza';
}

class ImpactPage {
  ImpactPage.fromJson(Map<String, dynamic> json)
    : total = json['total'] as int,
      number = json['page'] as int,
      size = json['page_size'] as int,
      items = (json['items'] as List<dynamic>)
          .cast<Map<String, dynamic>>()
          .map(ImpactSummary.fromJson)
          .toList(growable: false);

  final int total;
  final int number;
  final int size;
  final List<ImpactSummary> items;

  int get lastPage => total == 0 ? 1 : (total + size - 1) ~/ size;
}

class ImpactEvidence {
  ImpactEvidence.fromJson(Map<String, dynamic> json)
    : domain = json['origin_domain'] as String?,
      quote = json['verbatim_snippet'] as String?,
      refId = json['ref_id'] as String?,
      filename = json['filename'] as String?,
      moduleId = json['module_id'] as String?,
      ownerName = json['owner_name'] as String?;

  final String? domain;
  final String? quote;
  final String? refId;
  final String? filename;
  final String? moduleId;
  final String? ownerName;

  bool get isCode => domain == 'CODE';
}

class ImpactOccurrence {
  ImpactOccurrence.fromJson(Map<String, dynamic> json)
    : occurredAt = DateTime.parse(json['occurred_at'] as String),
      origin = ImpactEvidence.fromJson(
        json['origin_side'] as Map<String, dynamic>? ?? json,
      ),
      affected = switch (json['affected_side']) {
        final Map<String, dynamic> side => ImpactEvidence.fromJson(side),
        _ => null,
      };

  final DateTime occurredAt;
  final ImpactEvidence origin;
  final ImpactEvidence? affected;
}

class ImpactDetail {
  ImpactDetail.fromJson(Map<String, dynamic> json)
    : summary = ImpactSummary.fromJson(json),
      recommendation = json['actionable_recommendation'] as String,
      origin = ImpactEvidence.fromJson(json['origin_side'] as Map<String, dynamic>),
      affected = ImpactEvidence.fromJson(json['affected_side'] as Map<String, dynamic>),
      resolvedBy = json['resolved_by_member_id'] as String?,
      resolvedAt = _optionalDate(json['resolved_at'] as String?),
      timeline = (json['evidence_timeline'] as List<dynamic>)
          .cast<Map<String, dynamic>>()
          .map(ImpactOccurrence.fromJson)
          .toList() {
    timeline.sort((a, b) => a.occurredAt.compareTo(b.occurredAt));
  }

  final ImpactSummary summary;
  final String recommendation;
  final ImpactEvidence origin;
  final ImpactEvidence affected;
  final String? resolvedBy;
  final DateTime? resolvedAt;
  final List<ImpactOccurrence> timeline;
}

DateTime? _optionalDate(String? value) =>
    value == null ? null : DateTime.parse(value);
