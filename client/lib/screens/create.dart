import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api.dart';
import '../queue_code.dart';
import '../session.dart';
import '../theme.dart';

/// Создание очереди: название, вид, за сколько человек предупреждать. После создания — код и QR.
class CreateScreen extends StatefulWidget {
  const CreateScreen({super.key, required this.api});

  final ApiClient api;

  @override
  State<CreateScreen> createState() => _CreateScreenState();
}

class _CreateScreenState extends State<CreateScreen> {
  final _title = TextEditingController();
  final _name = TextEditingController();
  String _type = 'regular';
  int _before = 2;
  String? _error;
  bool _busy = false;
  Map<String, dynamic>? _created;

  @override
  void initState() {
    super.initState();
    Session.load().then((t) {
      if (mounted && t != null) setState(() => widget.api.guestToken ??= t);
    });
  }

  Future<void> _create() async {
    final title = _title.text.trim();
    if (title.isEmpty) {
      setState(() => _error = 'Как назвать очередь?');
      return;
    }
    if (widget.api.guestToken == null && _name.text.trim().isEmpty) {
      setState(() => _error = 'Как тебя показать в очереди?');
      return;
    }
    setState(() => _busy = true);
    try {
      if (widget.api.guestToken == null) {
        await widget.api.guest(_name.text.trim());
        await Session.save(widget.api.guestToken!);
      }
      final q = await widget.api.createQueue(title, type: _type, notifyBefore: _before);
      setState(() {
        _created = q;
        _error = null;
      });
    } on ApiError catch (e) {
      setState(() => _error = e.message);
    } catch (_) {
      setState(() => _error = 'Нет связи с сервером');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _title.dispose();
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(_created == null ? 'Новая очередь' : 'Очередь создана')),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 440),
          child: ListView(
            padding: const EdgeInsets.all(16),
            shrinkWrap: true,
            children: _created == null ? _form(context) : _done(context, _created!),
          ),
        ),
      ),
    );
  }

  List<Widget> _form(BuildContext context) {
    final p = Palette.of(context);
    return [
      TextField(
        key: const Key('title'),
        controller: _title,
        maxLength: 50,
        decoration: const InputDecoration(labelText: 'Название', hintText: 'Очередь к 304 ауд.'),
      ),
      if (widget.api.guestToken == null)
        TextField(
          key: const Key('creator'),
          controller: _name,
          maxLength: 50,
          decoration: const InputDecoration(labelText: 'Твоё имя в очереди'),
        ),
      const SizedBox(height: 8),
      SegmentedButton<String>(
        segments: const [
          ButtonSegment(value: 'regular', label: Text('Обычная')),
          ButtonSegment(value: 'business', label: Text('Бизнес')),
        ],
        selected: {_type},
        onSelectionChanged: (v) => setState(() => _type = v.first),
      ),
      const SizedBox(height: 6),
      Text(
        _type == 'regular'
            ? 'Управляет первый в очереди: прошёл — нажал «Следующий». Ты встанешь первым.'
            : 'Для кофейни или приёма: оператор вызывает следующего и записывает вручную.',
        style: TextStyle(color: p.soft, fontSize: 13),
      ),
      const SizedBox(height: 14),
      Row(children: [
        const Expanded(child: Text('Предупреждать, когда перед человеком осталось')),
        IconButton(
          tooltip: 'Меньше',
          onPressed: _before > 1 ? () => setState(() => _before--) : null,
          icon: const Icon(Icons.remove),
        ),
        Text('$_before', key: const Key('before'), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
        IconButton(
          tooltip: 'Больше',
          onPressed: _before < 10 ? () => setState(() => _before++) : null,
          icon: const Icon(Icons.add),
        ),
      ]),
      if (_error != null)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text(_error!, style: const TextStyle(color: Colors.redAccent)),
        ),
      const SizedBox(height: 12),
      FilledButton(
        onPressed: _busy ? null : _create,
        child: Text(_busy ? 'Создаём…' : 'Создать и получить QR'),
      ),
    ];
  }

  List<Widget> _done(BuildContext context, Map<String, dynamic> q) {
    final p = Palette.of(context);
    final code = q['code'] as String;
    final link = widget.api.joinLink(code);
    return [
      Text(q['title'] as String, style: TextStyle(fontSize: 24, fontWeight: FontWeight.w800, color: p.ink)),
      const SizedBox(height: 12),
      Center(
        child: Text(QueueCode.pretty(code),
            key: const Key('code'),
            style: TextStyle(fontSize: 34, fontWeight: FontWeight.w800, letterSpacing: 6, color: p.lead)),
      ),
      const SizedBox(height: 12),
      Center(
        child: ClipRRect(
          borderRadius: BorderRadius.circular(16),
          child: Image.network(
            widget.api.qrImage(code).toString(),
            width: 220,
            height: 220,
            errorBuilder: (_, __, ___) => const SizedBox(height: 40, child: Center(child: Text('QR не загрузился'))),
          ),
        ),
      ),
      const SizedBox(height: 10),
      Text('Распечатай QR и повесь у двери. Код: ${QueueCode.pretty(code)}',
          textAlign: TextAlign.center, style: TextStyle(color: p.soft)),
      const SizedBox(height: 14),
      OutlinedButton.icon(
        icon: const Icon(Icons.link),
        label: const Text('Скопировать ссылку'),
        onPressed: () async {
          await Clipboard.setData(ClipboardData(text: link));
          if (context.mounted) {
            ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Ссылка скопирована')));
          }
        },
      ),
      const SizedBox(height: 8),
      FilledButton(
        onPressed: () => Navigator.pushReplacementNamed(context, '/position', arguments: code),
        child: Text(q['type'] == 'business' ? 'К очереди' : 'Моё место'),
      ),
    ];
  }
}
