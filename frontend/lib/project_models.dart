import 'impact_models.dart';

class MeetingsPage {
  MeetingsPage.fromJson(Map<String, dynamic> json)
    : total = json['total'] as int,
      number = json['page'] as int,
      size = json['page_size'] as int,
      items = _records(json, 'items').map(MeetingSummary.fromJson).toList();

  final int total;
  final int number;
  final int size;
  final List<MeetingSummary> items;

  bool get hasNext => number * size < total;
}

class MeetingSummary {
  MeetingSummary.fromJson(Map<String, dynamic> json)
    : id = json['id'] as String,
      title = json['title'] as String?,
      source = json['source'] as String,
      occurredAt = DateTime.parse(json['occurred_at'] as String),
      clarity = json['clarity_score'] as int,
      executiveSummary = json['executive_summary'] as String,
      missingCount = json['missing_stakeholder_count'] as int;

  final String id;
  final String? title;
  final String source;
  final DateTime occurredAt;
  final int clarity;
  final String executiveSummary;
  final int missingCount;

  String get sourceLabel => switch (source) {
    'MEET' => 'Google Meet',
    'DRIVE' => 'Google Drive',
    'GMAIL' => 'Gmail',
    _ => source,
  };

  String get displayTitle => title ?? 'Conversación de $sourceLabel';
}

class MeetingDetail {
  MeetingDetail.fromJson(Map<String, dynamic> json)
    : summary = MeetingSummary.fromJson(json),
      attendees = (json['attendees'] as List).cast<String>(),
      absent = _records(json, 'missing_stakeholders')
          .map(AbsentStakeholder.fromJson)
          .toList(),
      smells = _records(json, 'governance_smells')
          .map(GovernanceSmell.fromJson)
          .toList(),
      impacts = _records(json, 'impacts').map(ImpactSummary.fromJson).toList();

  final MeetingSummary summary;
  final List<String> attendees;
  final List<AbsentStakeholder> absent;
  final List<GovernanceSmell> smells;
  final List<ImpactSummary> impacts;
}

class AbsentStakeholder {
  AbsentStakeholder.fromJson(Map<String, dynamic> json)
    : name = (json['name'] ?? json['member_id']) as String,
      modules = (json['module_ids'] as List).cast<String>();

  final String name;
  final List<String> modules;
}

class GovernanceSmell {
  GovernanceSmell.fromJson(Map<String, dynamic> json)
    : kind = json['kind'] as String,
      reason = json['reason'] as String,
      quote = json['verbatim_snippet'] as String;

  final String kind;
  final String reason;
  final String quote;

  String get label => switch (kind) {
    'ORPHAN_ACTION' => 'Acción huérfana',
    'AMBIGUOUS_SCOPE' => 'Alcance ambiguo',
    'UNRESOLVED_BLOCKER' => 'Bloqueo sin resolver',
    _ => kind,
  };
}

enum ModuleHealth {
  blocked('Bloqueante'),
  warning('Advertencia'),
  aligned('Alineado');

  const ModuleHealth(this.label);
  final String label;

  static ModuleHealth fromWire(String value) => switch (value) {
    'CRITICAL_BLOCKER' => blocked,
    'WARNING' => warning,
    'ALIGNED' => aligned,
    _ => throw FormatException('Estado de módulo desconocido: $value'),
  };
}

class DependencyMap {
  DependencyMap.fromJson(Map<String, dynamic> json)
    : nodes = _records(json, 'nodes').map(DependencyNode.fromJson).toList(),
      edges = _records(json, 'edges').map(DependencyEdge.fromJson).toList();

  final List<DependencyNode> nodes;
  final List<DependencyEdge> edges;
}

class DependencyNode {
  DependencyNode.fromJson(Map<String, dynamic> json)
    : id = json['id'] as String,
      ownerId = json['owner_member_id'] as String,
      health = ModuleHealth.fromWire(json['status'] as String),
      impactCount = json['active_impact_count'] as int;

  final String id;
  final String ownerId;
  final ModuleHealth health;
  final int impactCount;
}

class DependencyEdge {
  DependencyEdge.fromJson(Map<String, dynamic> json)
    : source = json['source'] as String,
      target = json['target'] as String;

  final String source;
  final String target;
}

Iterable<Map<String, dynamic>> _records(Map<String, dynamic> json, String key) =>
    (json[key] as List).cast<Map<String, dynamic>>();
