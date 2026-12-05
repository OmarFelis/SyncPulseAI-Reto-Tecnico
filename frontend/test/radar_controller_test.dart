import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:syncpulse_ai/api_client.dart';
import 'package:syncpulse_ai/impact_models.dart';
import 'package:syncpulse_ai/radar_controller.dart';

void main() {
  test('aplica filtros, guarda la resolución y actualiza el radar activo', () async {
    var state = ImpactState.open;
    var saves = 0;
    final history = <Map<String, String>>[];
    final mutations = <String>[];
    final api = _api((request) async {
      expect(request.headers['authorization'], 'Bearer radar-jwt');
      final path = request.url.path;
      if (path.endsWith('/topology')) {
        return _json({
          'modules': [
            {'module_id': 'payments-api'},
            {'module_id': 'mobile-checkout'},
          ],
        });
      }
      if (path.endsWith('/dependencies')) {
        final filters = request.url.queryParameters;
        history.add(filters);
        final stateFilter = filters['state'];
        final visible = stateFilter == null
            ? state.isActive
            : stateFilter == state.wireValue;
        return _page(visible ? [_summary(state)] : []);
      }
      if (path.endsWith('/impact-1/state')) {
        expect(request.method, 'PATCH');
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        final value = body['state'] as String;
        mutations.add(value);
        state = ImpactState.parse(value);
        return _json(_detail(state));
      }
      if (path.endsWith('/dependencies/impact-1')) return _json(_detail(state));
      fail('Ruta inesperada ${request.url}');
    });
    final radar = RadarController(
      api,
      'corepay',
      onSessionExpired: () => fail('JWT inesperadamente vencido'),
      onStateSaved: () => saves++,
    );
    addTearDown(api.close);
    addTearDown(radar.dispose);

    await radar.refresh();
    expect(radar.modules, contains('mobile-checkout'));
    await radar.filterBy(
      severity: ImpactSeverity.critical,
      state: null,
      moduleId: 'payments-api',
    );
    const activeFilters = {
      'page': '1',
      'severity': 'CRITICAL_BLOCKER',
      'module_id': 'payments-api',
    };
    expect(history.last, activeFilters);
    await radar.openImpact('impact-1');
    expect(radar.detail?.origin.quote, '+  return 200\n-  return 422');
    expect(radar.detail?.affected.quote, 'Devolver HTTP 422.');
    expect(radar.detail?.timeline.single.affected?.domain, 'CONVERSATION');

    await radar.saveState(ImpactState.acknowledged);
    expect(radar.page?.items.single.state, ImpactState.acknowledged);
    await radar.saveState(ImpactState.aligned);
    expect(radar.page?.items, isEmpty);
    expect(radar.detail?.summary.state, ImpactState.aligned);
    expect(history.last, activeFilters);
    expect(mutations, ['ACKNOWLEDGED', 'RESOLVED_ALIGNED']);
    expect(saves, 2);

    await radar.filterBy(
      severity: ImpactSeverity.critical,
      state: ImpactState.aligned,
      moduleId: 'payments-api',
    );
    expect(history.last, {...activeFilters, 'state': 'RESOLVED_ALIGNED'});
    expect(radar.page?.items.single.id, 'impact-1');
  });

  test('una respuesta tardía no reemplaza el resultado del filtro actual', () async {
    final originalRequested = Completer<void>();
    final original = Completer<http.Response>();
    final api = _api((request) async {
      if (request.url.queryParameters['severity'] == null) {
        originalRequested.complete();
        return original.future;
      }
      return _page([]);
    });
    final radar = RadarController(
      api,
      'corepay',
      onSessionExpired: () => fail('JWT inesperadamente vencido'),
      onStateSaved: () {},
    );
    addTearDown(api.close);
    addTearDown(radar.dispose);

    final first = radar.filterBy(severity: null, state: null, moduleId: null);
    await originalRequested.future;
    await radar.filterBy(
      severity: ImpactSeverity.warning,
      state: null,
      moduleId: null,
    );
    original.complete(_page([_summary(ImpactState.open)]));
    await first;

    expect(radar.severity, ImpactSeverity.warning);
    expect(radar.page?.items, isEmpty);
    expect(radar.loadingList, isFalse);
  });

  test('lee la evidencia plana de gobernanza aunque falte una cita afectada', () {
    final detail = ImpactDetail.fromJson({
      ..._summary(ImpactState.open),
      'impact_category': 'GOVERNANCE_GAP',
      'actionable_recommendation': 'Confirma la decisión con Carlos.',
      'origin_side': _conversation,
      'affected_side': {'module_id': 'payments-api', 'owner_name': 'Carlos'},
      'evidence_timeline': [
        {
          'occurred_at': _date,
          'ref_id': 'meet-1',
          'verbatim_snippet': 'Devolver HTTP 422.',
        },
      ],
    });

    expect(detail.affected.ownerName, 'Carlos');
    expect(detail.affected.quote, isNull);
    expect(detail.timeline.single.origin.quote, 'Devolver HTTP 422.');
    expect(detail.timeline.single.affected, isNull);
  });
}

const _date = '2026-12-05T20:00:00Z';
const _conversation = {
  'origin_domain': 'CONVERSATION',
  'verbatim_snippet': 'Devolver HTTP 422.',
};
const _code = {
  'origin_domain': 'CODE',
  'filename': 'src/settlement.py',
  'verbatim_snippet': '+  return 200\n-  return 422',
};

Map<String, Object?> _summary(ImpactState state) => {
  'id': 'impact-1',
  'impact_category': 'SPEC_CODE_DRIFT',
  'severity': 'CRITICAL_BLOCKER',
  'confidence_score': 0.9,
  'resolution_state': state.wireValue,
  'target_module_id': 'payments-api',
  'occurrence_count': 1,
  'occurred_at': _date,
};

Map<String, Object?> _detail(ImpactState state) => {
  ..._summary(state),
  'actionable_recommendation': 'Alinea el código con el acuerdo.',
  'origin_side': _code,
  'affected_side': _conversation,
  'evidence_timeline': [
    {'occurred_at': _date, 'origin_side': _code, 'affected_side': _conversation},
  ],
};

http.Response _page(List<Map<String, Object?>> items) =>
    _json({'items': items, 'total': items.length, 'page': 1, 'page_size': 20});

http.Response _json(Map<String, Object?> data) => http.Response(
  jsonEncode(data),
  200,
  headers: {'content-type': 'application/json; charset=utf-8'},
);

ApiClient _api(MockClientHandler handler) =>
    ApiClient('http://localhost:8000/api/v1', transport: MockClient(handler))
      ..setSession(
        const DemoSession(
          token: 'radar-jwt',
          role: DemoRole.techLead,
          displayName: 'Elena',
          projectId: 'corepay',
        ),
      );
