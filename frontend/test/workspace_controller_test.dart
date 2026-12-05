import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:syncpulse_ai/api_client.dart';
import 'package:syncpulse_ai/workspace_controller.dart';

void main() {
  test('cada rol consulta su bandeja con el JWT de su sesión', () async {
    final requestedRoles = <String>[];
    final inboxTokens = <String?>[];
    final aiTokens = <String?>[];
    final controller = _controller((request) async {
      switch (request.url.path) {
        case '/api/v1/auth/demo-session':
          final role = _requestedRole(request);
          requestedRoles.add(role);
          return _session(role);
        case '/api/v1/projects/corepay/notifications':
          final token = request.headers['authorization'];
          inboxTokens.add(token);
          return _inbox(token == 'Bearer token-TECH_LEAD' ? 2 : 1);
        case '/api/v1/system/ai-status':
          aiTokens.add(request.headers['authorization']);
          return _aiHealth;
      }
      fail('Ruta inesperada ${request.url}');
    });
    addTearDown(controller.dispose);

    await controller.start();
    expect(controller.session?.role, DemoRole.techLead);
    expect(controller.notifications?.unreadCount, 2);
    expect(controller.health?.available, isTrue);

    await controller.selectRole(DemoRole.developer);
    expect(controller.session?.role, DemoRole.developer);
    expect(controller.session?.displayName, 'Sofía');
    expect(controller.notifications?.unreadCount, 1);

    await controller.selectRole(DemoRole.developer);
    expect(requestedRoles, ['TECH_LEAD', 'DEVELOPER']);
    expect(inboxTokens, ['Bearer token-TECH_LEAD', 'Bearer token-DEVELOPER']);
    expect(aiTokens, inboxTokens);
  });

  test('una respuesta tardía de Elena no cambia la bandeja de Sofía', () async {
    final elenaInboxStarted = Completer<void>();
    final elenaInbox = Completer<http.Response>();
    final controller = _controller((request) async {
      switch (request.url.path) {
        case '/api/v1/auth/demo-session':
          return _session(_requestedRole(request));
        case '/api/v1/projects/corepay/notifications':
          if (request.headers['authorization'] == 'Bearer token-TECH_LEAD') {
            elenaInboxStarted.complete();
            return elenaInbox.future;
          }
          return _inbox(1);
        case '/api/v1/system/ai-status':
          return _aiHealth;
      }
      fail('Ruta inesperada ${request.url}');
    });
    addTearDown(controller.dispose);

    final initialLoad = controller.start();
    await elenaInboxStarted.future;
    await controller.selectRole(DemoRole.developer);
    elenaInbox.complete(_inbox(2));
    await initialLoad;

    expect(controller.session?.role, DemoRole.developer);
    expect(controller.notifications?.unreadCount, 1);
  });

  test('la demo solicita el código y lo conserva al cambiar de rol', () async {
    final receivedCodes = <String?>[];
    final controller = _controller((request) async {
      switch (request.url.path) {
        case '/api/v1/auth/demo-session':
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          final code = body['access_code'] as String?;
          receivedCodes.add(code);
          if (code != 'demo-test-code') {
            return http.Response('{"detail":"Ingresa un código de acceso válido."}', 403);
          }
          return _session(_requestedRole(request));
        case '/api/v1/projects/corepay/notifications':
          return _inbox(0);
        case '/api/v1/system/ai-status':
          return _aiHealth;
      }
      fail('Ruta inesperada ${request.url}');
    });
    addTearDown(controller.dispose);

    await controller.start();
    expect(controller.demoAccessRequired, isTrue);
    expect(controller.session, isNull);
    await controller.unlockDemo('demo-test-code');
    expect(controller.demoAccessRequired, isFalse);
    expect(controller.session?.role, DemoRole.techLead);
    await controller.selectRole(DemoRole.developer);
    expect(controller.session?.role, DemoRole.developer);
    expect(receivedCodes, [null, 'demo-test-code', 'demo-test-code']);
  });
}

WorkspaceController _controller(MockClientHandler handler) => WorkspaceController(
  ApiClient('http://localhost:8000/api/v1', transport: MockClient(handler)),
);

String _requestedRole(http.Request request) {
  expect(request.method, 'POST');
  expect(request.headers['authorization'], isNull);
  final body = jsonDecode(request.body) as Map<String, dynamic>;
  return body['role'] as String;
}

http.Response _session(String role) => _json({
  'access_token': 'token-$role',
  'token_type': 'bearer',
  'profile': {
    'display_name': role == 'TECH_LEAD' ? 'Elena' : 'Sofía',
    'role': role,
    'projects': ['corepay'],
  },
});

http.Response _inbox(int unread) => _json({
  'unread_count': unread,
  'total': unread,
  'items': [
    for (var index = 0; index < unread; index++)
      {
        'impact_category': 'GOVERNANCE_GAP',
        'severity': 'WARNING',
        'module_id': 'mobile-checkout',
        'is_read': false,
        'created_at': '2026-12-05T20:00:00Z',
      },
  ],
});

http.Response get _aiHealth => _json({
  'status': 'ok',
  'models': {'extractor': 'modelo-extractor', 'judge': 'modelo-juez'},
});

http.Response _json(Map<String, Object?> data) => http.Response(
  jsonEncode(data),
  200,
  headers: {'content-type': 'application/json; charset=utf-8'},
);
