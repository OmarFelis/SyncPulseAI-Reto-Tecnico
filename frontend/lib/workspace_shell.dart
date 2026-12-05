import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'api_client.dart';
import 'app_theme.dart';
import 'meeting_view.dart';
import 'radar_view.dart';
import 'simulation_drawer.dart';
import 'topology_view.dart';
import 'workspace_controller.dart';

enum _Destination { overview, radar, meetings, topology, inbox }

class WorkspaceShell extends StatefulWidget {
  const WorkspaceShell({
    required this.controller,
    this.linkedProject,
    this.linkedImpact,
    super.key,
  });

  final WorkspaceController controller;
  final String? linkedProject;
  final String? linkedImpact;

  @override
  State<WorkspaceShell> createState() => _WorkspaceShellState();
}

class _WorkspaceShellState extends State<WorkspaceShell> {
  final _scaffold = GlobalKey<ScaffoldState>();
  _Destination _destination = _Destination.overview;
  String? _radarModule;
  String? _radarImpact;
  String? _radarProject;

  @override
  void initState() {
    super.initState();
    final impact = widget.linkedImpact;
    final project = widget.linkedProject;
    if (impact != null && impact.isNotEmpty && project != null && project.isNotEmpty) {
      _destination = _Destination.radar;
      _radarProject = project;
      _radarImpact = impact;
    }
  }

  void _navigate(int index) {
    setState(() {
      _destination = _Destination.values[index];
      _radarModule = null;
      _radarImpact = null;
      _radarProject = null;
    });
    if (_destination == _Destination.inbox) {
      unawaited(widget.controller.refreshInbox());
    }
  }

  void _openInbox() => _navigate(_Destination.inbox.index);

  void _openRadar({String? module, String? impact}) {
    setState(() {
      _destination = _Destination.radar;
      _radarModule = module;
      _radarImpact = impact;
      _radarProject = null;
    });
  }

  void _openSimulation() {
    _navigate(_Destination.topology.index);
    _scaffold.currentState?.openEndDrawer();
  }

  Widget _content(WorkspaceController controller) {
    final session = controller.session;
    if (session != null) {
      switch (_destination) {
        case _Destination.radar:
          final impact = _radarProject == null || _radarProject == session.projectId
              ? _radarImpact
              : null;
          return RadarView(
            key: ValueKey((session, _radarModule, impact)),
            workspace: controller,
            session: session,
            initialModule: _radarModule,
            initialImpact: impact,
          );
        case _Destination.meetings:
          return MeetingView(
            key: ObjectKey(session),
            workspace: controller,
            session: session,
            openImpact: (id) => _openRadar(impact: id),
          );
        case _Destination.topology:
          return TopologyView(
            key: ObjectKey(session),
            workspace: controller,
            session: session,
            openModule: (id) => _openRadar(module: id),
          );
        case _Destination.overview || _Destination.inbox:
          break;
      }
    }
    return _WorkspaceContent(
      controller: controller,
      showInbox: _destination == _Destination.inbox,
      openInbox: _openInbox,
      openImpact: (id) => _openRadar(impact: id),
    );
  }

  @override
  Widget build(BuildContext context) {
    final controller = widget.controller;
    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) => LayoutBuilder(
        builder: (context, layout) {
          final useRail = layout.maxWidth >= 720;
          final extendedRail = layout.maxWidth >= 1040;
          return Scaffold(
            key: _scaffold,
            endDrawer: controller.session == null
                ? null
                : SimulationDrawer(
                    controller: controller.simulation,
                    openRadar: () => _openRadar(),
                  ),
            body: SafeArea(
              child: Row(
                children: [
                  if (useRail) ...[
                    NavigationRail(
                      backgroundColor: AppTheme.background,
                      extended: extendedRail,
                      minExtendedWidth: 224,
                      labelType: extendedRail
                          ? NavigationRailLabelType.none
                          : NavigationRailLabelType.all,
                      leading: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 18),
                        child: _Brand(showName: extendedRail),
                      ),
                      selectedIndex: _destination.index,
                      onDestinationSelected: _navigate,
                      destinations: const [
                        NavigationRailDestination(
                          icon: Icon(Icons.dashboard_outlined),
                          selectedIcon: Icon(Icons.dashboard_rounded),
                          label: Text('Resumen'),
                        ),
                        NavigationRailDestination(
                          icon: Icon(Icons.radar),
                          label: Text('Radar'),
                        ),
                        NavigationRailDestination(
                          icon: Icon(Icons.groups_outlined),
                          label: Text('Auditoría'),
                        ),
                        NavigationRailDestination(
                          icon: Icon(Icons.account_tree_outlined),
                          label: Text('Mapa'),
                        ),
                        NavigationRailDestination(
                          icon: Icon(Icons.notifications_none_rounded),
                          selectedIcon: Icon(Icons.notifications_rounded),
                          label: Text('Notificaciones'),
                        ),
                      ],
                    ),
                    const VerticalDivider(width: 1),
                  ],
                  Expanded(
                    child: Column(
                      children: [
                        _WorkspaceHeader(
                          controller: controller,
                          showBrand: !useRail,
                          openInbox: _openInbox,
                          openSimulation: _openSimulation,
                        ),
                        const Divider(height: 1),
                        Expanded(child: _content(controller)),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            bottomNavigationBar: useRail
                ? null
                : NavigationBar(
                    backgroundColor: AppTheme.surface,
                    labelBehavior: NavigationDestinationLabelBehavior.onlyShowSelected,
                    selectedIndex: _destination.index,
                    onDestinationSelected: _navigate,
                    destinations: const [
                      NavigationDestination(
                        icon: Icon(Icons.dashboard_outlined),
                        selectedIcon: Icon(Icons.dashboard_rounded),
                        label: 'Resumen',
                      ),
                      NavigationDestination(
                        icon: Icon(Icons.radar),
                        label: 'Radar',
                      ),
                      NavigationDestination(
                        icon: Icon(Icons.groups_outlined),
                        label: 'Auditoría',
                      ),
                      NavigationDestination(
                        icon: Icon(Icons.account_tree_outlined),
                        label: 'Mapa',
                      ),
                      NavigationDestination(
                        icon: Icon(Icons.notifications_none_rounded),
                        selectedIcon: Icon(Icons.notifications_rounded),
                        label: 'Notificaciones',
                      ),
                    ],
                  ),
          );
        },
      ),
    );
  }
}

class _Brand extends StatelessWidget {
  const _Brand({this.showName = true});

  final bool showName;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(
        width: 36,
        height: 36,
        decoration: BoxDecoration(
          color: AppTheme.primarySurface,
          borderRadius: BorderRadius.circular(11),
        ),
        child: const Icon(Icons.radar, color: AppTheme.primary, size: 22),
      ),
      if (showName) ...[
        const SizedBox(width: 10),
        const Text(
          'SyncPulse AI',
          style: TextStyle(fontWeight: FontWeight.w700, fontSize: 17),
        ),
      ],
    ],
  );
}

class _WorkspaceHeader extends StatelessWidget {
  const _WorkspaceHeader({
    required this.controller,
    required this.showBrand,
    required this.openInbox,
    required this.openSimulation,
  });

  final WorkspaceController controller;
  final bool showBrand;
  final VoidCallback openInbox;
  final VoidCallback openSimulation;

  @override
  Widget build(BuildContext context) {
    final project = controller.session?.projectName;
    final leading = Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (showBrand) const _Brand(),
        if (showBrand && project != null) const SizedBox(width: 14),
        if (project != null)
          Flexible(
            child: Text(
              project,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                color: AppTheme.muted,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
      ],
    );
    final actions = Wrap(
      spacing: 9,
      runSpacing: 8,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        _HealthChip(controller: controller),
        _RolePicker(controller: controller),
        if (controller.session != null)
          ListenableBuilder(
            listenable: controller.simulation,
            builder: (context, _) => FilledButton.tonalIcon(
              onPressed: openSimulation,
              icon: const Icon(Icons.science_outlined, size: 18),
              label: Text(controller.simulation.tracking ? 'Ver simulación' : 'Simular'),
            ),
          ),
        _InboxBell(
          unread: controller.notifications?.unreadCount,
          onPressed: controller.session == null ? null : openInbox,
        ),
      ],
    );
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
      child: LayoutBuilder(
        builder: (context, layout) {
          if (layout.maxWidth < 620) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (showBrand || project != null) ...[
                  leading,
                  const SizedBox(height: 10),
                ],
                actions,
              ],
            );
          }
          return Row(children: [Expanded(child: leading), actions]);
        },
      ),
    );
  }
}

class _HealthChip extends StatelessWidget {
  const _HealthChip({required this.controller});

  final WorkspaceController controller;

  @override
  Widget build(BuildContext context) {
    final (label, color) = switch ((
      controller.checkingHealth,
      controller.health?.available,
    )) {
      (true, _) => ('IA consultando', AppTheme.muted),
      (false, true) => ('IA operativa', AppTheme.success),
      (false, false) => ('IA no disponible', AppTheme.warning),
      _ => ('IA sin estado', AppTheme.muted),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 7),
      decoration: BoxDecoration(
        border: Border.all(color: AppTheme.outline),
        borderRadius: BorderRadius.circular(24),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.circle, size: 7, color: color),
          const SizedBox(width: 7),
          Text(label, style: TextStyle(color: color, fontSize: 12)),
        ],
      ),
    );
  }
}

class _RolePicker extends StatelessWidget {
  const _RolePicker({required this.controller});

  final WorkspaceController controller;

  @override
  Widget build(BuildContext context) {
    final session = controller.session;
    final role = session?.role ?? controller.requestedRole;
    final switching = controller.switchingRole;
    return PopupMenuButton<DemoRole>(
      tooltip: 'Cambiar rol de demostración',
      enabled: !switching,
      initialValue: session?.role,
      onSelected: (role) => unawaited(controller.selectRole(role)),
      itemBuilder: (context) => [
        for (final option in DemoRole.values)
          PopupMenuItem(
            value: option,
            child: Text('${option.displayName} · ${option.label}'),
          ),
      ],
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
        decoration: BoxDecoration(
          color: AppTheme.surface,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: AppTheme.outline),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.person_outline, size: 17, color: AppTheme.primary),
            const SizedBox(width: 7),
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  session?.displayName ?? role.displayName,
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 13,
                  ),
                ),
                Text(
                  role.label,
                  style: const TextStyle(color: AppTheme.muted, fontSize: 11),
                ),
              ],
            ),
            const SizedBox(width: 8),
            if (switching)
              const SizedBox.square(
                dimension: 13,
                child: CircularProgressIndicator(strokeWidth: 2),
              )
            else
              const Icon(Icons.keyboard_arrow_down, size: 17),
          ],
        ),
      ),
    );
  }
}

class _InboxBell extends StatelessWidget {
  const _InboxBell({required this.unread, required this.onPressed});

  final int? unread;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    final count = unread;
    return IconButton(
      tooltip: count == null
          ? 'Notificaciones'
          : 'Notificaciones sin leer ($count)',
      onPressed: onPressed,
      icon: Badge(
        isLabelVisible: count != null && count > 0,
        label: Text(count != null && count > 99 ? '99+' : '${count ?? 0}'),
        backgroundColor: AppTheme.primary,
        textColor: AppTheme.background,
        child: const Icon(Icons.notifications_none_rounded),
      ),
    );
  }
}

class _WorkspaceContent extends StatelessWidget {
  const _WorkspaceContent({
    required this.controller,
    required this.showInbox,
    required this.openInbox,
    required this.openImpact,
  });

  final WorkspaceController controller;
  final bool showInbox;
  final VoidCallback openInbox;
  final ValueChanged<String> openImpact;

  @override
  Widget build(BuildContext context) {
    final session = controller.session;
    final error = controller.sessionError;
    final theme = Theme.of(context).textTheme;

    if (session == null) {
      return Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(20),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 460),
            child: _Panel(
              title: 'Sesión de demostración',
              child: controller.demoAccessRequired
                  ? _DemoAccessForm(controller: controller)
                  : _PanelMessage(
                      text: error ?? 'Conectando con CorePay…',
                      busy: controller.switchingRole,
                      retry: error == null ? null : () => unawaited(controller.start()),
                    ),
            ),
          ),
        ),
      );
    }

    final inbox = _InboxPanel(
      controller: controller,
      preview: !showInbox,
      openInbox: openInbox,
      openImpact: openImpact,
    );
    final health = _HealthPanel(controller: controller);
    return SingleChildScrollView(
      key: ValueKey(showInbox),
      padding: const EdgeInsets.fromLTRB(20, 26, 20, 32),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 1140),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                showInbox ? 'Notificaciones' : 'Resumen de ${session.projectName}',
                style: theme.headlineMedium?.copyWith(fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 6),
              Text(
                '${session.displayName} · ${session.role.label}',
                style: const TextStyle(color: AppTheme.muted),
              ),
              if (error != null) ...[
                const SizedBox(height: 18),
                Text(error, style: const TextStyle(color: AppTheme.warning)),
              ],
              const SizedBox(height: 22),
              if (showInbox)
                inbox
              else
                LayoutBuilder(
                  builder: (context, constraints) {
                    if (constraints.maxWidth < 720) {
                      return Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [inbox, const SizedBox(height: 16), health],
                      );
                    }
                    return Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(flex: 3, child: inbox),
                        const SizedBox(width: 18),
                        Expanded(flex: 2, child: health),
                      ],
                    );
                  },
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _DemoAccessForm extends StatefulWidget {
  const _DemoAccessForm({required this.controller});

  final WorkspaceController controller;

  @override
  State<_DemoAccessForm> createState() => _DemoAccessFormState();
}

class _DemoAccessFormState extends State<_DemoAccessForm> {
  final _code = TextEditingController();

  void _submit() {
    if (_code.text.trim().isNotEmpty) {
      unawaited(widget.controller.unlockDemo(_code.text));
    }
  }

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final busy = widget.controller.switchingRole;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          controller: _code,
          enabled: !busy,
          obscureText: true,
          textInputAction: TextInputAction.go,
          decoration: const InputDecoration(labelText: 'Código de acceso'),
          onSubmitted: (_) => _submit(),
        ),
        const SizedBox(height: 10),
        if (widget.controller.sessionError case final error?)
          Text(error, style: const TextStyle(color: AppTheme.muted)),
        const SizedBox(height: 10),
        FilledButton(
          onPressed: busy ? null : _submit,
          child: Text(busy ? 'Conectando…' : 'Entrar a CorePay'),
        ),
      ],
    );
  }
}

class _InboxPanel extends StatelessWidget {
  const _InboxPanel({
    required this.controller,
    required this.preview,
    required this.openInbox,
    required this.openImpact,
  });

  final WorkspaceController controller;
  final bool preview;
  final VoidCallback openInbox;
  final ValueChanged<String> openImpact;

  @override
  Widget build(BuildContext context) {
    final page = controller.notifications;
    final error = controller.inboxError;
    final items = page?.items ?? const <InboxNotification>[];
    final unread = page?.unreadCount;
    final rows = preview ? items.take(4).toList(growable: false) : items;
    final refresh = controller.loadingInbox
        ? null
        : () => unawaited(controller.refreshInbox());

    return _Panel(
      title: preview ? 'Notificaciones recientes' : 'Bandeja',
      trailing: IconButton(
        tooltip: 'Actualizar notificaciones',
        onPressed: refresh,
        icon: const Icon(Icons.refresh, size: 20),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (unread != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Text(
                '$unread sin leer',
                style: const TextStyle(
                  color: AppTheme.primary,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
          if (error != null)
            _PanelMessage(text: error, retry: refresh)
          else if (controller.loadingInbox && page == null)
            const _PanelMessage(text: 'Cargando notificaciones…', busy: true)
          else if (items.isEmpty)
            const _PanelMessage(text: 'La bandeja está vacía para esta sesión.')
          else ...[
            for (final item in rows) ...[
              const Divider(height: 1),
              _NotificationRow(
                item: item,
                onTap: switch (item.impactId) {
                  final String id => () => openImpact(id),
                  null => null,
                },
              ),
            ],
            if (!preview && page != null && items.length < page.total)
              Text(
                'Mostrando ${items.length} de ${page.total}',
                style: const TextStyle(color: AppTheme.muted),
              ),
          ],
          if (preview)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton(
                onPressed: openInbox,
                child: const Text('Ver bandeja'),
              ),
            ),
        ],
      ),
    );
  }
}

class _NotificationRow extends StatelessWidget {
  const _NotificationRow({required this.item, this.onTap});

  final InboxNotification item;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final local = item.createdAt.toLocal();
    final date = MaterialLocalizations.of(context).formatCompactDate(local);
    final details = [
      if (item.moduleId case final module?) module,
      date,
      if (!item.isRead) 'Sin leer',
      if (item.deliveryStatus == 'SENT') 'Correo confirmado',
      if (item.deliveryStatus == 'FAILED') 'Falló el envío de correo',
    ];
    final color = item.isCritical ? AppTheme.danger : AppTheme.warning;
    final row = Padding(
      padding: const EdgeInsets.symmetric(vertical: 13),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            item.isCritical ? Icons.error_outline : Icons.warning_amber_rounded,
            semanticLabel: item.isCritical ? 'Bloqueo crítico' : 'Advertencia',
            size: 19,
            color: color,
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  item.title,
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 4),
                Text(
                  details.join(' · '),
                  style: const TextStyle(color: AppTheme.muted, fontSize: 12),
                ),
              ],
            ),
          ),
        ],
      ),
    );
    return onTap == null
        ? row
        : InkWell(
            onTap: onTap,
            child: row,
          );
  }
}

class _HealthPanel extends StatelessWidget {
  const _HealthPanel({required this.controller});

  final WorkspaceController controller;

  @override
  Widget build(BuildContext context) {
    final health = controller.health;
    final error = controller.healthError;
    final busy = controller.checkingHealth;
    final refresh = busy ? null : () => unawaited(controller.refreshHealth());
    const modelLabels = {
      'extractor': 'Extractor',
      'judge': 'Juez',
    };
    return _Panel(
      title: 'Motor de IA',
      trailing: IconButton(
        tooltip: 'Consultar estado de IA',
        onPressed: refresh,
        icon: const Icon(Icons.refresh, size: 20),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (error != null)
            _PanelMessage(text: error, retry: refresh)
          else if (health == null)
            _PanelMessage(text: 'Consultando modelos de IA…', busy: busy)
          else ...[
            Text(
              health.available ? 'Modelos disponibles' : 'Servicio no disponible',
              style: TextStyle(
                color: health.available ? AppTheme.success : AppTheme.warning,
              ),
            ),
            const SizedBox(height: 10),
            for (final model in health.models.entries) ...[
              const Divider(height: 1),
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 10),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      modelLabels[model.key] ?? model.key,
                      style: const TextStyle(color: AppTheme.muted, fontSize: 12),
                    ),
                    const SizedBox(height: 4),
                    SelectableText(
                      model.value,
                      style: const TextStyle(fontSize: 13),
                    ),
                  ],
                ),
              ),
            ],
          ],
        ],
      ),
    );
  }
}

class _Panel extends StatelessWidget {
  const _Panel({required this.title, required this.child, this.trailing});

  final String title;
  final Widget child;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(18),
    decoration: BoxDecoration(
      color: AppTheme.surface,
      border: Border.all(color: AppTheme.outline),
      borderRadius: BorderRadius.circular(14),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                title,
                style: Theme.of(context).textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            if (trailing case final widget?) widget,
          ],
        ),
        const SizedBox(height: 8),
        child,
      ],
    ),
  );
}

class _PanelMessage extends StatelessWidget {
  const _PanelMessage({required this.text, this.busy = false, this.retry});

  final String text;
  final bool busy;
  final VoidCallback? retry;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 10),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            if (busy) ...[
              const SizedBox.square(
                dimension: 16,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
              const SizedBox(width: 10),
            ],
            Expanded(
              child: Text(text, style: const TextStyle(color: AppTheme.muted)),
            ),
          ],
        ),
        if (retry != null)
          TextButton(onPressed: retry, child: const Text('Reintentar')),
      ],
    ),
  );
}
