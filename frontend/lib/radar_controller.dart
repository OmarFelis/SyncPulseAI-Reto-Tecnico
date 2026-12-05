import 'package:flutter/foundation.dart';

import 'api_client.dart';
import 'impact_models.dart';

class RadarController extends ChangeNotifier {
  RadarController(
    this._api,
    this._projectId, {
    required this.onSessionExpired,
    required this.onStateSaved,
  });

  final ApiClient _api;
  final String _projectId;
  final VoidCallback onSessionExpired;
  final VoidCallback onStateSaved;

  bool _disposed = false;
  int _listRequest = 0;
  int _detailRequest = 0;
  int _pageNumber = 1;

  ImpactSeverity? severity;
  ImpactState? stateFilter;
  String? moduleId;
  ImpactPage? page;
  List<String> modules = const [];
  String? selectedId;
  ImpactDetail? detail;

  bool loadingList = false;
  bool loadingModules = false;
  bool loadingDetail = false;
  bool saving = false;
  String? listError;
  String? modulesError;
  String? detailError;
  String? saveError;

  Future<void> refresh() async {
    await Future.wait([
      _loadList(_pageNumber),
      if (modules.isEmpty || modulesError != null) _loadModules(),
      if (selectedId case final id?) openImpact(id),
    ]);
  }

  Future<void> refreshList() => _loadList(_pageNumber);

  Future<void> filterBy({
    required ImpactSeverity? severity,
    required ImpactState? state,
    required String? moduleId,
  }) async {
    if (saving) return;
    this.severity = severity;
    stateFilter = state;
    this.moduleId = moduleId;
    await _loadList(1);
  }

  Future<void> changePage(int number) async {
    if (saving || page == null || number < 1 || number > page!.lastPage) return;
    await _loadList(number);
  }

  Future<void> _loadList(int number) async {
    if (_disposed) return;
    final request = ++_listRequest;
    _pageNumber = number;
    loadingList = true;
    listError = null;
    page = null;
    notifyListeners();
    try {
      final result = await _api.impacts(
        _projectId,
        page: number,
        severity: severity,
        state: stateFilter,
        moduleId: moduleId,
      );
      if (_disposed || request != _listRequest) return;
      if (number > result.lastPage) {
        await _loadList(result.lastPage);
        return;
      }
      page = result;
    } on ApiFailure catch (error) {
      if (_disposed || request != _listRequest) return;
      listError = error.message;
      if (error.statusCode == 401) onSessionExpired();
    } finally {
      if (!_disposed && request == _listRequest) {
        loadingList = false;
        notifyListeners();
      }
    }
  }

  Future<void> _loadModules() async {
    if (_disposed || loadingModules) return;
    loadingModules = true;
    modulesError = null;
    try {
      final result = await _api.projectModules(_projectId);
      if (!_disposed) modules = result;
    } on ApiFailure catch (error) {
      if (!_disposed) {
        modulesError = error.message;
        if (error.statusCode == 401) onSessionExpired();
      }
    } finally {
      if (!_disposed) {
        loadingModules = false;
        notifyListeners();
      }
    }
  }

  Future<void> openImpact(String id) async {
    if (_disposed) return;
    final request = ++_detailRequest;
    selectedId = id;
    loadingDetail = true;
    detail = null;
    detailError = null;
    saveError = null;
    notifyListeners();
    try {
      final result = await _api.impact(_projectId, id);
      if (!_disposed && request == _detailRequest) detail = result;
    } on ApiFailure catch (error) {
      if (_disposed || request != _detailRequest) return;
      detailError = error.message;
      if (error.statusCode == 401) onSessionExpired();
    } finally {
      if (!_disposed && request == _detailRequest) {
        loadingDetail = false;
        notifyListeners();
      }
    }
  }

  Future<void> saveState(ImpactState state) async {
    final selected = detail?.summary;
    if (_disposed ||
        saving ||
        selected == null ||
        !selected.state.isActive ||
        state == selected.state) {
      return;
    }
    saving = true;
    saveError = null;
    notifyListeners();
    try {
      final updated = await _api.changeImpactState(_projectId, selected.id, state);
      onStateSaved();
      if (_disposed) return;
      if (selectedId == selected.id) detail = updated;
      await _loadList(_pageNumber);
    } on ApiFailure catch (error) {
      if (_disposed) return;
      if (error.statusCode == 401) {
        onSessionExpired();
      } else if (error.statusCode == 409) {
        await refresh();
        if (!_disposed && selectedId == selected.id) {
          saveError = 'El impacto cambió en otra sesión. Revisa su estado actual.';
        }
      } else {
        saveError = error.message;
      }
    } finally {
      if (!_disposed) {
        saving = false;
        notifyListeners();
      }
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
