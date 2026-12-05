import 'dart:async';

import 'package:flutter/foundation.dart';

import 'api_client.dart';
import 'simulation_models.dart';

class SimulationController extends ChangeNotifier {
  SimulationController(
    this._api, {
    required this.onSessionExpired,
    required this.onFinished,
  });

  final ApiClient _api;
  final void Function(DemoSession) onSessionExpired;
  final void Function(String projectId, SimulationRun run) onFinished;

  static const pollInterval = Duration(seconds: 2);
  static const _pollTimeout = Duration(minutes: 4);

  DemoSession? _session;
  String? _projectId;
  Timer? _timer;
  final _elapsed = Stopwatch();
  final _events = <String, PipelineTelemetry>{};
  bool _polling = false;
  bool _disposed = false;
  int _generation = 0;

  SimulationRun? run;
  bool submitting = false;
  bool paused = false;
  String? error;

  PipelineTelemetry? event(String id) => _events[id];
  bool get finished => run?.eventIds.every(
    (id) => _events[id]?.state.terminal ?? false,
  ) ?? false;
  bool get hasFailures =>
      _events.values.any((item) => item.state == PipelineState.failed);
  bool get tracking => run != null && !finished && !paused;
  bool get canStart => _session != null && !submitting && !tracking;
  int get completedCount =>
      _events.values.where((item) => item.state.terminal).length;

  void bindSession(DemoSession? session) {
    _session = session;
    if (session == null) {
      _stopTimer();
      return;
    }
    if (_projectId != session.projectId) {
      _projectId = session.projectId;
      ++_generation;
      _stopTimer();
      _events.clear();
      run = null;
      error = null;
      paused = false;
      submitting = false;
      _polling = false;
    }
    if (tracking) _scheduleTimer();
    notifyListeners();
  }

  Future<void> start(DemoScenario scenario) async {
    final session = _session;
    if (_disposed || session == null || !canStart) return;
    final generation = ++_generation;
    _polling = false;
    submitting = true;
    error = null;
    notifyListeners();
    try {
      final accepted = await _api.startSimulation(session.projectId, scenario);
      if (!_current(generation)) return;
      run = accepted;
      _events.clear();
      paused = false;
      _elapsed.reset();
      if (_session != null) _scheduleTimer();
    } on ApiFailure catch (failure) {
      if (!_current(generation)) return;
      error = failure.message;
      if (failure.statusCode == 401 && identical(session, _session)) {
        onSessionExpired(session);
      }
    } finally {
      if (_current(generation)) {
        submitting = false;
        notifyListeners();
      }
    }
  }

  void resume() {
    if (_disposed || !paused || run == null || _session == null) return;
    paused = false;
    error = null;
    _elapsed.reset();
    _scheduleTimer();
    notifyListeners();
  }

  Future<void> poll() async {
    final activeRun = run;
    final session = _session;
    if (_disposed || !tracking || _polling || activeRun == null || session == null) {
      return;
    }
    if (_elapsed.elapsed >= _pollTimeout) {
      _pause('Se agotó el tiempo de seguimiento. Puedes reanudar la consulta.');
      notifyListeners();
      return;
    }
    final generation = _generation;
    _polling = true;
    try {
      final results = await Future.wait([
        for (final id in activeRun.eventIds)
          if (!(_events[id]?.state.terminal ?? false)) _readEvent(id),
      ]);
      if (!_current(generation)) return;
      error = null;
      for (final (id, telemetry, failure) in results) {
        if (telemetry != null &&
            telemetry.eventId == id &&
            telemetry.runId == activeRun.id &&
            telemetry.projectId == session.projectId) {
          _events[id] = telemetry;
        } else if (failure?.statusCode == 401) {
          if (identical(session, _session)) onSessionExpired(session);
        } else if (failure?.statusCode == 404 || failure?.statusCode == 403) {
          _pause(failure!.message);
        } else {
          error ??= failure?.message ?? 'La telemetría no coincide con la corrida.';
        }
      }
      if (finished) {
        _stopTimer();
        onFinished(session.projectId, activeRun);
      }
    } finally {
      if (_current(generation)) {
        _polling = false;
        notifyListeners();
      }
    }
  }

  Future<(String, PipelineTelemetry?, ApiFailure?)> _readEvent(String id) async {
    try {
      return (id, await _api.eventTelemetry(id), null);
    } on ApiFailure catch (failure) {
      return (id, null, failure);
    }
  }

  bool _current(int generation) => !_disposed && generation == _generation;

  void _scheduleTimer() {
    if (_timer != null) return;
    _elapsed.start();
    _timer = Timer.periodic(pollInterval, (_) => unawaited(poll()));
  }

  void _stopTimer() {
    _timer?.cancel();
    _timer = null;
    _elapsed.stop();
  }

  void _pause(String message) {
    paused = true;
    error = message;
    _stopTimer();
  }

  @override
  void dispose() {
    _disposed = true;
    _stopTimer();
    super.dispose();
  }
}
