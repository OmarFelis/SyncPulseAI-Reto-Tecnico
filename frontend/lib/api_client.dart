import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'impact_models.dart';
import 'project_models.dart';
import 'simulation_models.dart';

enum DemoRole {
  techLead('TECH_LEAD', 'Elena', 'Tech Lead'),
  developer('DEVELOPER', 'Sofía', 'Mobile Dev');

  const DemoRole(this.wireValue, this.displayName, this.label);

  final String wireValue;
  final String displayName;
  final String label;
}

class DemoSession {
  const DemoSession({
    required this.token,
    required this.role,
    required this.displayName,
    required this.projectId,
  });

  factory DemoSession.fromJson(Map<String, dynamic> json, DemoRole role) {
    final profile = json['profile'] as Map<String, dynamic>;
    final token = json['access_token'] as String;
    final projects = profile['projects'] as List<dynamic>;
    if (profile['role'] != role.wireValue ||
        token.isEmpty ||
        projects.isEmpty ||
        json['token_type'] != 'bearer') {
      throw const FormatException('Sesión demo inválida');
    }
    return DemoSession(
      token: token,
      role: role,
      displayName: profile['display_name'] as String,
      projectId: projects.first as String,
    );
  }

  final String token;
  final DemoRole role;
  final String displayName;
  final String projectId;

  String get projectName => projectId == 'corepay' ? 'CorePay' : projectId;
}

class InboxNotification {
  const InboxNotification({
    required this.category,
    required this.severity,
    required this.moduleId,
    required this.isRead,
    required this.createdAt,
    this.impactId,
    this.deliveryStatus,
  });

  factory InboxNotification.fromJson(Map<String, dynamic> json) =>
      InboxNotification(
        category: json['impact_category'] as String,
        severity: json['severity'] as String,
        moduleId: json['module_id'] as String?,
        isRead: json['is_read'] as bool,
        createdAt: DateTime.parse(json['created_at'] as String),
        impactId: json['impact_id'] as String?,
        deliveryStatus:
            (json['external_delivery'] as Map<String, dynamic>?)?['status'] as String?,
      );

  final String category;
  final String severity;
  final String? moduleId;
  final bool isRead;
  final DateTime createdAt;
  final String? impactId;
  final String? deliveryStatus;

  String get title => impactCategoryLabel(category);

  bool get isCritical => severity == 'CRITICAL_BLOCKER';
}

class InboxPage {
  const InboxPage({
    required this.unreadCount,
    required this.total,
    required this.items,
  });

  factory InboxPage.fromJson(Map<String, dynamic> json) => InboxPage(
    unreadCount: json['unread_count'] as int,
    total: json['total'] as int,
    items: (json['items'] as List<dynamic>)
        .map((item) => InboxNotification.fromJson(item as Map<String, dynamic>))
        .toList(growable: false),
  );

  final int unreadCount;
  final int total;
  final List<InboxNotification> items;
}

class AiHealth {
  const AiHealth({required this.available, required this.models});

  factory AiHealth.fromJson(Map<String, dynamic> json) => AiHealth(
    available: json['status'] == 'ok',
    models: Map<String, String>.from(json['models'] as Map),
  );

  final bool available;
  final Map<String, String> models;
}

class ApiFailure implements Exception {
  const ApiFailure(this.message, {this.statusCode});

  final String message;
  final int? statusCode;
}

class ApiClient {
  ApiClient(String baseUrl, {http.Client? transport})
    : _base = Uri.parse('${baseUrl.replaceFirst(RegExp(r'/+$'), '')}/') {
    _client = _JwtClient(transport ?? http.Client(), _base);
  }

  final Uri _base;
  late final _JwtClient _client;
  static const _timeout = Duration(seconds: 15);

  void setSession(DemoSession? session) => _client.token = session?.token;

  Future<DemoSession> demoSession(DemoRole role, {String? accessCode}) => _decode(
    () => _client.post(
      _base.resolve('auth/demo-session'),
      headers: const {'Content-Type': 'application/json'},
      body: jsonEncode({
        'role': role.wireValue,
        if (accessCode != null) 'access_code': accessCode,
      }),
    ),
    (json) => DemoSession.fromJson(json, role),
  );

  Future<InboxPage> inbox(String projectId) => _decode(
    () => _client.get(
      _base.resolve(
        'projects/${Uri.encodeComponent(projectId)}/notifications?page_size=20',
      ),
    ),
    InboxPage.fromJson,
  );

  Future<AiHealth> aiHealth() => _decode(
    () => _client.get(_base.resolve('system/ai-status')),
    AiHealth.fromJson,
    readUnavailable: true,
  );

  Future<List<String>> projectModules(String projectId) => _decode(
    () => _client.get(_base.resolve('${_projectPath(projectId)}/topology')),
    (json) => (json['modules'] as List<dynamic>)
        .cast<Map<String, dynamic>>()
        .map((module) => module['module_id'] as String)
        .toList(growable: false),
  );

  Future<MeetingsPage> meetings(String projectId, int page) => _decode(
    () => _client.get(_base.resolve('${_projectPath(projectId)}/meetings?page=$page')),
    MeetingsPage.fromJson,
  );

  Future<MeetingDetail> meeting(String projectId, String id) => _decode(
    () => _client.get(
      _base.resolve('${_projectPath(projectId)}/meetings/${Uri.encodeComponent(id)}'),
    ),
    MeetingDetail.fromJson,
  );

  Future<DependencyMap> dependencyMap(String projectId) => _decode(
    () => _client.get(_base.resolve('${_projectPath(projectId)}/dependencies/graph')),
    DependencyMap.fromJson,
  );

  Future<SimulationRun> startSimulation(
    String projectId,
    DemoScenario scenario,
  ) => _decode(
    () => _client.post(
      _base.resolve('ingest/simulate'),
      headers: const {'Content-Type': 'application/json'},
      body: jsonEncode({
        'project_id': projectId,
        'scenario': scenario.wireValue,
        'reset_before': false,
      }),
    ),
    SimulationRun.fromJson,
  );

  Future<PipelineTelemetry> eventTelemetry(String id) => _decode(
    () => _client.get(_base.resolve('ingest/events/${Uri.encodeComponent(id)}')),
    PipelineTelemetry.fromJson,
  );

  Future<ImpactPage> impacts(
    String projectId, {
    required int page,
    ImpactSeverity? severity,
    ImpactState? state,
    String? moduleId,
  }) => _decode(
    () => _client.get(
      _base.resolve('${_projectPath(projectId)}/dependencies').replace(
        queryParameters: {
          'page': '$page',
          if (severity != null) 'severity': severity.wireValue,
          if (state != null) 'state': state.wireValue,
          if (moduleId != null) 'module_id': moduleId,
        },
      ),
    ),
    ImpactPage.fromJson,
  );

  Future<ImpactDetail> impact(String projectId, String impactId) => _decode(
    () => _client.get(_impactUri(projectId, impactId)),
    ImpactDetail.fromJson,
  );

  Future<ImpactDetail> changeImpactState(
    String projectId,
    String impactId,
    ImpactState state,
  ) => _decode(
    () => _client.patch(
      _impactUri(projectId, impactId, suffix: '/state'),
      headers: const {'Content-Type': 'application/json'},
      body: jsonEncode({'state': state.wireValue}),
    ),
    ImpactDetail.fromJson,
  );

  String _projectPath(String projectId) =>
      'projects/${Uri.encodeComponent(projectId)}';

  Uri _impactUri(String projectId, String impactId, {String suffix = ''}) =>
      _base.resolve(
        '${_projectPath(projectId)}/dependencies/${Uri.encodeComponent(impactId)}$suffix',
      );

  Future<T> _decode<T>(
    Future<http.Response> Function() send,
    T Function(Map<String, dynamic>) read, {
    bool readUnavailable = false,
  }) async {
    try {
      final response = await send().timeout(_timeout);
      final body = utf8.decode(response.bodyBytes);
      final ok = response.statusCode >= 200 && response.statusCode < 300;
      if (!ok && !(readUnavailable && response.statusCode == 503)) {
        throw ApiFailure(
          _responseDetail(body) ?? 'La API respondió HTTP ${response.statusCode}.',
          statusCode: response.statusCode,
        );
      }
      final json = jsonDecode(body) as Map<String, dynamic>;
      return read(json);
    } on TimeoutException {
      throw const ApiFailure('La API tardó demasiado en responder.');
    } on http.ClientException {
      throw const ApiFailure('No se pudo conectar con la API de SyncPulse.');
    } on FormatException {
      throw const ApiFailure('La API devolvió una respuesta inesperada.');
    } on TypeError {
      throw const ApiFailure('La API devolvió una respuesta inesperada.');
    }
  }

  String? _responseDetail(String body) {
    try {
      final json = jsonDecode(body);
      final detail = json is Map<String, dynamic> ? json['detail'] : null;
      return detail is String && detail.isNotEmpty ? detail : null;
    } on FormatException {
      return null;
    }
  }

  void close() => _client.close();
}

class _JwtClient extends http.BaseClient {
  _JwtClient(this._transport, Uri base)
    : _base = base,
      _demoPath = base.resolve('auth/demo-session').path;

  final http.Client _transport;
  final Uri _base;
  final String _demoPath;
  String? token;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) {
    final activeToken = token;
    if (activeToken != null &&
        request.url.origin == _base.origin &&
        request.url.path.startsWith(_base.path) &&
        request.url.path != _demoPath) {
      request.headers['Authorization'] = 'Bearer $activeToken';
    }
    return _transport.send(request);
  }

  @override
  void close() => _transport.close();
}
