import 'package:flutter/material.dart';

import '../api.dart';
import '../queue_code.dart';
import '../session.dart';
import '../theme.dart';

/// Главная: ввести код, создать очередь, мои очереди.
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, this.api});

  final ApiClient? api;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final _code = TextEditingController();
  String? _error;
  List<Map<String, dynamic>> _mine = const [];

  @override
  void initState() {
    super.initState();
    _loadMine();
  }

  /// Очереди, где я стою или которыми управляю, — по токену из этого браузера.
  Future<void> _loadMine() async {
    final api = widget.api;
    if (api == null) return;
    try {
      api.guestToken ??= await Session.load();
      final mine = await api.myQueues();
      if (mounted) setState(() => _mine = mine);
    } catch (_) {
      // нет связи — список просто не показываем
    }
  }

  void _open() {
    if (!QueueCode.isValid(_code.text)) {
      setState(() => _error = 'Код — 6 символов, без 0, O, 1 и I');
      return;
    }
    Navigator.pushNamed(context, '/join', arguments: QueueCode.normalize(_code.text));
  }

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('SmartQueue')),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 420),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                TextField(
                  key: const Key('code'),
                  controller: _code,
                  textCapitalization: TextCapitalization.characters,
                  decoration: InputDecoration(labelText: 'Код очереди', errorText: _error),
                  onSubmitted: (_) => _open(),
                ),
                const SizedBox(height: 12),
                FilledButton(
                  onPressed: _open,
                  style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                  child: const Text('Встать в очередь'),
                ),
                const SizedBox(height: 12),
                OutlinedButton(
                  onPressed: () => Navigator.pushNamed(context, '/create'),
                  style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                  child: const Text('Создать очередь'),
                ),
                const SizedBox(height: 4),
                TextButton(
                  onPressed: () => Navigator.pushNamed(context, '/feedback'),
                  child: const Text('Оставить отзыв'),
                ),
                if (_mine.isNotEmpty) ...[
                  const SizedBox(height: 24),
                  const Text('Мои очереди', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 18)),
                  const SizedBox(height: 8),
                  for (final q in _mine) _MyQueue(q),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _MyQueue extends StatelessWidget {
  const _MyQueue(this.q);

  final Map<String, dynamic> q;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final me = q['me'] as Map<String, dynamic>?;
    final role = q['role'] as String?;
    final closed = q['status'] == 'closed';
    final sub = closed
        ? 'завершена'
        : me != null && me['position'] != null
            ? 'ты ${me['position']}-й'
            : role == 'owner' || role == 'operator'
                ? 'ты оператор · ждут ${q['waiting']}'
                : 'ждут ${q['waiting']}';
    return Card(
      margin: const EdgeInsets.only(bottom: 6),
      child: ListTile(
        title: Text(q['title'] as String, style: const TextStyle(fontWeight: FontWeight.w700)),
        subtitle: Text('${QueueCode.pretty(q['code'] as String)} · $sub', style: TextStyle(color: p.soft)),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.pushNamed(context, '/position', arguments: q['code']),
      ),
    );
  }
}
