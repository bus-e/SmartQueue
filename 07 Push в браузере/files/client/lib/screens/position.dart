import 'dart:async';

import 'package:flutter/material.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../api.dart';
import '../push/push.dart';
import '../queue_code.dart';
import '../session.dart';
import '../theme.dart';
import '../widgets/dot_number.dart';

/// «Моё место»: номер из точек, кто в очереди, кнопки.
/// Сервер по WebSocket сообщает об изменении очереди — место обновляется сразу (тест Т4: не позже 2 с).
/// Если соединение оборвалось, место обновляется опросом раз в 10 секунд.
class PositionScreen extends StatefulWidget {
  const PositionScreen({super.key, required this.api, required this.code, this.refresh = const Duration(seconds: 10)});

  final ApiClient api;
  final String code;
  final Duration refresh;

  @override
  State<PositionScreen> createState() => _PositionScreenState();
}

class _PositionScreenState extends State<PositionScreen> {
  Map<String, dynamic>? _queue;
  Map<String, dynamic>? _me;
  String? _role; // creator, owner, operator или null
  String? _pushKey; // ключ сервера для push; null — push не настроен
  bool _pushOn = false;
  List<Map<String, dynamic>> _entries = const [];
  String? _error;
  Timer? _timer;
  WebSocketChannel? _ws;
  StreamSubscription<dynamic>? _events;

  @override
  void initState() {
    super.initState();
    _load();
    _listen();
    _timer = Timer.periodic(widget.refresh, (_) => _load());
    if (pushSupported) {
      widget.api.pushKey().then((k) {
        if (mounted) setState(() => _pushKey = k);
      }).catchError((_) {});
    }
  }

  void _listen() {
    try {
      _ws = WebSocketChannel.connect(widget.api.events(widget.code));
      _events = _ws!.stream.listen((_) => _load(), onError: (_) {}, cancelOnError: true);
    } catch (_) {
      // без WebSocket остаётся опрос
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _events?.cancel();
    _ws?.sink.close();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      widget.api.guestToken ??= await Session.load();
      final q = await widget.api.queue(widget.code);
      final me = await widget.api.me(widget.code);
      final mine = await widget.api.myQueues();
      final role = mine.where((x) => x['code'] == q['code']).map((x) => x['role'] as String?).firstOrNull;
      final staff = role == 'owner' || role == 'operator';
      final list = me == null && !staff ? <Map<String, dynamic>>[] : await widget.api.entries(widget.code);
      final notes = await widget.api.notifications();
      if (!mounted) return;
      setState(() {
        _queue = q;
        _me = me;
        _role = role;
        _entries = list;
        _error = null;
      });
      for (final n in notes) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text('${n['title']}: ${n['text']}'),
          duration: const Duration(seconds: 8),
        ));
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Нет связи с сервером — пробуем ещё раз');
    }
  }

  Future<void> _enablePush() async {
    final key = _pushKey;
    if (key == null) return;
    final sub = await subscribePush(key);
    if (sub == null) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('Уведомления не разрешены в браузере')));
      }
      return;
    }
    try {
      await widget.api.addPush(sub);
      if (mounted) setState(() => _pushOn = true);
    } on ApiError catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  Future<void> _close() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Завершить очередь?'),
        content: const Text('Все, кто стоит, получат уведомление, встать в очередь будет нельзя.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Отмена')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Завершить')),
        ],
      ),
    );
    if (ok != true) return;
    try {
      await widget.api.closeQueue(widget.code);
      await _load();
    } on ApiError catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  Future<void> _act(int id, String status) async {
    try {
      await widget.api.setStatus(id, status);
      if (status == 'left' && mounted) {
        Navigator.pushNamedAndRemoveUntil(context, '/', (_) => false);
        return;
      }
      await _load();
    } on ApiError catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final me = _me;
    final pos = me?['position'] as int?;
    final canNext = me?['can_next'] == true;
    final takeAt = me?['take_over_at'] as String?;
    final canTake = takeAt != null && DateTime.parse(takeAt).isBefore(DateTime.now().toUtc());
    final open = _queue?['status'] == 'open';
    // убрать не пришедшего может управляющий: первый в обычной очереди, владелец или оператор в бизнес-очереди
    final manager = open && (canNext || _role == 'owner' || _role == 'operator');
    final canClose = open && (_role == 'creator' || _role == 'owner');
    final eta = me?['eta_minutes'] as int?;

    // цвет экрана = состояние
    final (bg, accent, title) = switch ((pos, canNext, _queue?['status'])) {
      (_, _, 'closed') => (p.page, p.soft, 'Очередь завершена'),
      (1, true, _) => (p.leadBg, p.lead, 'Твоя очередь'),
      (1, false, _) => (p.nextBg, p.next, 'Ты первый'),
      (2, _, _) => (p.nextBg, p.next, 'Ты следующий'),
      (int n, _, _) => (p.wait, p.ink, 'Ты $n-й'),
      _ => (p.page, p.soft, me == null && _queue != null ? 'Ты не в очереди' : '…'),
    };

    return Scaffold(
      backgroundColor: bg,
      appBar: AppBar(
        backgroundColor: bg,
        title: Text(_queue?['title'] as String? ?? 'Очередь ${QueueCode.pretty(widget.code)}'),
      ),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: [
              if (pos != null) Center(child: DotNumber(pos.toString().padLeft(2, '0'), cell: 13, color: accent)),
              const SizedBox(height: 12),
              Text(title,
                  textAlign: TextAlign.center,
                  style: TextStyle(fontSize: 30, fontWeight: FontWeight.w800, color: accent)),
              if (me != null && pos != null && pos > 1)
                Text('Перед тобой — ${me['ahead']}. Сейчас у двери: ${_queue?['now_serving'] ?? '—'}',
                    textAlign: TextAlign.center, style: TextStyle(color: p.soft)),
              if (eta != null && eta > 0)
                Text('Примерно $eta мин.',
                    key: const Key('eta'), textAlign: TextAlign.center, style: TextStyle(color: p.soft)),
              if (canNext)
                Text('Зайди. Когда выйдешь — нажми «Следующий», и очередь сдвинется у всех.',
                    textAlign: TextAlign.center, style: TextStyle(color: p.soft)),
              if (_error != null)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(_error!, textAlign: TextAlign.center, style: const TextStyle(color: Colors.redAccent)),
                ),
              const SizedBox(height: 18),
              for (final e in _entries)
                _Person(e, p, onRemove: manager && e['is_me'] != true ? () => _act(e['id'] as int, 'removed') : null),
              const SizedBox(height: 18),
              if (canNext)
                FilledButton(
                  style: FilledButton.styleFrom(backgroundColor: p.lead, foregroundColor: Colors.white),
                  onPressed: () => _act(me!['id'] as int, 'served'),
                  child: const Text('Следующий'),
                ),
              if (canTake) ...[
                Text('Первый не нажимает «Следующий» больше 10 минут.',
                    textAlign: TextAlign.center, style: TextStyle(color: p.soft)),
                const SizedBox(height: 8),
                FilledButton(
                  style: FilledButton.styleFrom(backgroundColor: p.next, foregroundColor: Colors.white),
                  onPressed: () => _act(me!['first_id'] as int, 'removed'),
                  child: const Text('Забрать управление'),
                ),
              ],
              if (open && me != null && _pushKey != null && !_pushOn) ...[
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  icon: const Icon(Icons.notifications_active_outlined),
                  label: const Text('Уведомлять, даже если вкладка закрыта'),
                  onPressed: _enablePush,
                ),
              ],
              const SizedBox(height: 8),
              if (me != null && open)
                TextButton(onPressed: () => _act(me['id'] as int, 'left'), child: const Text('Выйти из очереди')),
              if (canClose)
                TextButton(
                  onPressed: _close,
                  style: TextButton.styleFrom(foregroundColor: Colors.redAccent),
                  child: const Text('Завершить очередь'),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Person extends StatelessWidget {
  const _Person(this.e, this.p, {this.onRemove});

  final Map<String, dynamic> e;
  final Palette p;
  final VoidCallback? onRemove; // «Убрать» — не пришёл

  @override
  Widget build(BuildContext context) {
    final mine = e['is_me'] == true;
    final name = mine ? 'Ты' : (e['name'] as String? ?? 'Участник');
    return Container(
      margin: const EdgeInsets.only(bottom: 6),
      padding: const EdgeInsets.fromLTRB(8, 8, 12, 8),
      decoration: BoxDecoration(color: mine ? p.ink : p.surface, borderRadius: BorderRadius.circular(16)),
      child: Row(children: [
        CircleAvatar(
          radius: 17,
          backgroundColor: mine ? p.wait : p.leadBg,
          child: Text('${e['position'] ?? '·'}', style: TextStyle(color: p.ink, fontWeight: FontWeight.w800)),
        ),
        const SizedBox(width: 11),
        Text(name, style: TextStyle(fontWeight: FontWeight.w700, color: mine ? p.page : p.ink)),
        const Spacer(),
        if (e['status'] == 'called') Text('вызван', style: TextStyle(color: p.next, fontWeight: FontWeight.w700)),
        if (onRemove != null)
          IconButton(
            tooltip: 'Убрать — не пришёл',
            icon: Icon(Icons.person_remove_outlined, color: p.soft),
            onPressed: onRemove,
          ),
      ]),
    );
  }
}
