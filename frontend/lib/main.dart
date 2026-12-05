import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'api_client.dart';
import 'app_theme.dart';
import 'workspace_controller.dart';
import 'workspace_shell.dart';

void main() => runApp(const SyncPulseApp());

class SyncPulseApp extends StatefulWidget {
  const SyncPulseApp({super.key});

  @override
  State<SyncPulseApp> createState() => _SyncPulseAppState();
}

class _SyncPulseAppState extends State<SyncPulseApp> {
  late final WorkspaceController _controller;

  @override
  void initState() {
    super.initState();
    const baseUrl = String.fromEnvironment(
      'API_BASE_URL',
      defaultValue: 'http://127.0.0.1:8000/api/v1',
    );
    _controller = WorkspaceController(
      ApiClient(baseUrl),
      demoAccessRequired: const bool.fromEnvironment('DEMO_CODE_REQUIRED'),
    );
    if (!_controller.demoAccessRequired) unawaited(_controller.start());
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final link = Uri.base.queryParameters;
    return MaterialApp(
      title: 'SyncPulse AI',
      debugShowCheckedModeBanner: false,
      locale: const Locale('es'),
      supportedLocales: const [Locale('es')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: AppTheme.dark,
      home: WorkspaceShell(
        controller: _controller,
        linkedProject: link['project'],
        linkedImpact: link['impact'],
      ),
    );
  }
}
