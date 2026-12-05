import 'dart:async';

import 'package:flutter/foundation.dart';

import 'api_client.dart';
import 'project_models.dart';
import 'radar_controller.dart';
import 'simulation_controller.dart';

class WorkspaceController extends ChangeNotifier {
  WorkspaceController(this._api, {this.demoAccessRequired = false}) {
    simulation = SimulationController(
      _api,
      onSessionExpired: (session) {
        if (_current(session)) _endExpiredSession();
      },
      onFinished: (projectId, run) {
        if (session?.projectId != projectId || _disposed) return;
        lastSimulationRun.value = run.id;
        unawaited(refreshInbox());
      },
    );
  }

  final ApiClient _api;
  late final SimulationController simulation;
  final lastSimulationRun = ValueNotifier<String?>(null);
  bool _disposed = false;
  String? _demoAccessCode;
  bool demoAccessRequired;

  DemoRole requestedRole = DemoRole.techLead;
  DemoSession? session;
  InboxPage? notifications;
  AiHealth? health;

  bool switchingRole = false;
  bool loadingInbox = false;
  bool checkingHealth = false;
  String? sessionError;
  String? inboxError;
  String? healthError;

  Future<void> start() => selectRole(requestedRole, renew: true);

  Future<void> unlockDemo(String code) async {
    if (switchingRole || code.trim().isEmpty) return;
    _demoAccessCode = code.trim();
    await start();
  }

  Future<MeetingsPage> loadMeetings(DemoSession session, int page) =>
      _projectRead(session, () => _api.meetings(session.projectId, page));

  Future<MeetingDetail> loadMeeting(DemoSession session, String id) =>
      _projectRead(session, () => _api.meeting(session.projectId, id));

  Future<DependencyMap> loadMap(DemoSession session) =>
      _projectRead(session, () => _api.dependencyMap(session.projectId));

  Future<T> _projectRead<T>(DemoSession session, Future<T> Function() read) async {
    try {
      return await read();
    } on ApiFailure catch (error) {
      if (error.statusCode == 401 && _current(session)) _endExpiredSession();
      rethrow;
    }
  }

  RadarController createRadar(DemoSession activeSession) => RadarController(
    _api,
    activeSession.projectId,
    onSessionExpired: () {
      if (_current(activeSession)) _endExpiredSession();
    },
    onStateSaved: () {
      if (_current(activeSession)) unawaited(refreshInbox());
    },
  );

  Future<void> selectRole(DemoRole role, {bool renew = false}) async {
    if (_disposed || switchingRole || (!renew && session?.role == role)) return;

    requestedRole = role;
    switchingRole = true;
    sessionError = null;
    notifyListeners();
    try {
      final next = await _api.demoSession(role, accessCode: _demoAccessCode);
      if (_disposed) return;
      demoAccessRequired = false;
      if (session?.projectId != next.projectId) lastSimulationRun.value = null;
      _api.setSession(next);
      session = next;
      simulation.bindSession(next);
      if (simulation.finished) lastSimulationRun.value = simulation.run?.id;
      sessionError = null;
      _clearWorkspaceState();
    } on ApiFailure catch (error) {
      if (_disposed) return;
      if (error.statusCode == 403) {
        _demoAccessCode = null;
        demoAccessRequired = true;
        _clearSession();
      }
      sessionError = error.statusCode == 404
          ? 'Activa ENABLE_DEMO_AUTH en FastAPI para iniciar una sesión demo.'
          : error.message;
      switchingRole = false;
      notifyListeners();
      return;
    }

    switchingRole = false;
    await Future.wait([refreshInbox(), refreshHealth()]);
  }

  Future<void> refreshInbox() async {
    final activeSession = session;
    if (_disposed || activeSession == null || loadingInbox) return;
    loadingInbox = true;
    inboxError = null;
    notifyListeners();
    try {
      final result = await _api.inbox(activeSession.projectId);
      if (_current(activeSession)) notifications = result;
    } on ApiFailure catch (error) {
      if (_current(activeSession)) {
        if (error.statusCode == 401) {
          _endExpiredSession();
        } else {
          inboxError = error.message;
        }
      }
    } finally {
      if (_current(activeSession)) {
        loadingInbox = false;
        notifyListeners();
      }
    }
  }

  Future<void> refreshHealth() async {
    final activeSession = session;
    if (_disposed || activeSession == null || checkingHealth) return;
    checkingHealth = true;
    healthError = null;
    notifyListeners();
    try {
      final result = await _api.aiHealth();
      if (_current(activeSession)) health = result;
    } on ApiFailure catch (error) {
      if (_current(activeSession)) {
        if (error.statusCode == 401) {
          _endExpiredSession();
        } else {
          healthError = error.message;
        }
      }
    } finally {
      if (_current(activeSession)) {
        checkingHealth = false;
        notifyListeners();
      }
    }
  }

  bool _current(DemoSession candidate) =>
      !_disposed && identical(session, candidate);

  void _clearWorkspaceState() {
    notifications = null;
    health = null;
    loadingInbox = false;
    checkingHealth = false;
    inboxError = null;
    healthError = null;
  }

  void _clearSession() {
    _api.setSession(null);
    session = null;
    simulation.bindSession(null);
    _clearWorkspaceState();
  }

  void _endExpiredSession() {
    _clearSession();
    sessionError = 'La sesión demo expiró. Iníciala de nuevo.';
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    simulation.dispose();
    lastSimulationRun.dispose();
    _api.close();
    super.dispose();
  }
}
