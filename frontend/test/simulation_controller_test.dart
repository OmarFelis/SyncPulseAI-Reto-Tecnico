import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:syncpulse_ai/api_client.dart';
import 'package:syncpulse_ai/simulation_controller.dart';
import 'package:syncpulse_ai/simulation_models.dart';

void main() {
  test('sigue los eventos pendientes y publica la corrida una vez al terminar', () async {
    const eventIds = ['evt-meeting', 'evt-commit'];
    final states = {
      'evt-meeting': PipelineState.extracting,
      'evt-commit': PipelineState.queued,
    };
    final requests = <(String, String?)>[];
    final completions = <(String, String)>[];
    final api = _api((request) async {
      if (request.method == 'POST') {
        expect(request.url.path, '/api/v1/ingest/simulate');
        expect(request.headers['authorization'], 'Bearer elena-token');
        expect(jsonDecode(request.body), {
          'scenario': 'DRIFT_AND_BLINDSPOT',
          'project_id': 'corepay',
          'reset_before': false,
        });
        return _run(eventIds);
      }
      final id = request.url.pathSegments.last;
      requests.add((id, request.headers['authorization']));
      return _event(id, states[id]!);
    });
    final simulation = SimulationController(
      api,
      onSessionExpired: (_) => fail('Sesión vencida'),
      onFinished: (project, run) => completions.add((project, run.id)),
    );
    addTearDown(api.close);
    addTearDown(simulation.dispose);
    _bind(api, simulation, DemoRole.techLead, 'elena-token');
    await simulation.start(DemoScenario.drift);

    await simulation.poll();
    expect(simulation.event('evt-meeting')?.state, PipelineState.extracting);
    states['evt-meeting'] = PipelineState.completed;
    states['evt-commit'] = PipelineState.crossing;
    await simulation.poll();
    expect(simulation.completedCount, 1);
    expect(completions, isEmpty);

    _bind(api, simulation, DemoRole.developer, 'sofia-token');
    requests.clear();
    states['evt-commit'] = PipelineState.completed;
    await simulation.poll();
    await simulation.poll();
    expect(requests, [('evt-commit', 'Bearer sofia-token')]);
    expect(simulation.tracking, isFalse);
    expect(simulation.hasFailures, isFalse);
    expect(completions, [('corepay', 'run-13')]);
  });

  test('evita consultas solapadas y reintenta un fallo temporal de telemetría', () async {
    final started = Completer<void>();
    final pending = Completer<http.Response>();
    var reads = 0;
    var completions = 0;
    final api = _api((request) async {
      if (request.method == 'POST') return _run(['evt-commit']);
      if (++reads == 1) {
        started.complete();
        return pending.future;
      }
      return _event('evt-commit', PipelineState.failed);
    });
    final simulation = SimulationController(
      api,
      onSessionExpired: (_) => fail('Sesión vencida'),
      onFinished: (_, _) => completions++,
    );
    addTearDown(api.close);
    addTearDown(simulation.dispose);
    _bind(api, simulation, DemoRole.techLead, 'elena-token');
    await simulation.start(DemoScenario.drift);

    final polling = simulation.poll();
    await started.future;
    await simulation.poll();
    expect(reads, 1);
    pending.complete(_json({'detail': 'Temporalmente no disponible'}, 503));
    await polling;
    expect(simulation.tracking, isTrue);
    expect(simulation.error, isNotNull);
    expect(completions, 0);

    await simulation.poll();
    expect(simulation.finished, isTrue);
    expect(simulation.hasFailures, isTrue);
    expect(simulation.event('evt-commit')?.errorCode, 'CROSS_JUDGE_ERROR');
    expect(completions, 1);
  });
}

ApiClient _api(MockClientHandler handler) =>
    ApiClient('http://localhost:8000/api/v1', transport: MockClient(handler));

void _bind(
  ApiClient api,
  SimulationController controller,
  DemoRole role,
  String token,
) {
  final session = DemoSession(
    token: token,
    role: role,
    displayName: role.displayName,
    projectId: 'corepay',
  );
  api.setSession(session);
  controller.bindSession(session);
}

http.Response _run(List<String> ids) => _json({
  'run_id': 'run-13',
  'scenario': 'DRIFT_AND_BLINDSPOT',
  'event_ids': ids,
}, 202);

http.Response _event(String id, PipelineState state) => _json({
  'event_id': id,
  'project_id': 'corepay',
  'simulation_run_id': 'run-13',
  'source': id == 'evt-meeting' ? 'CONVERSATION' : 'GITHUB',
  'state': state.wireValue,
  'stage_metrics': {'preprocess_ms': 0.1},
  if (state == PipelineState.failed) 'error_code': 'CROSS_JUDGE_ERROR',
});

http.Response _json(Map<String, Object?> data, [int status = 200]) =>
    http.Response(
      jsonEncode(data),
      status,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
