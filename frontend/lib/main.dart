import 'package:material_ui/material_ui.dart';

void main() => runApp(const SyncPulseApp());

class SyncPulseApp extends StatelessWidget {
  const SyncPulseApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'SyncPulse AI',
      debugShowCheckedModeBanner: false,
      theme: ThemeData.dark(useMaterial3: true),
      home: Scaffold(appBar: AppBar(title: const Text('SyncPulse AI'))),
    );
  }
}
