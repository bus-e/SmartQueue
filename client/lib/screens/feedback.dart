import 'package:flutter/material.dart';

import '../api.dart';
import '../session.dart';
import '../theme.dart';

/// Отзыв о сервисе: оценка звёздами и пара слов. Сводка отзывов — на странице /stats сервера.
class FeedbackScreen extends StatefulWidget {
  const FeedbackScreen({super.key, this.api});

  final ApiClient? api;

  @override
  State<FeedbackScreen> createState() => _FeedbackScreenState();
}

class _FeedbackScreenState extends State<FeedbackScreen> {
  final _text = TextEditingController();
  int _rating = 0;
  bool _sending = false;
  bool _sent = false;
  String? _error;

  Future<void> _send() async {
    final api = widget.api;
    if (api == null || _rating == 0) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      api.guestToken ??= await Session.load();
      final hadToken = api.guestToken != null;
      await api.feedback(_rating, _text.text);
      if (!hadToken && api.guestToken != null) await Session.save(api.guestToken!);
      if (mounted) setState(() => _sent = true);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Нет связи с сервером');
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Отзыв')),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 420),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: _sent
                ? Column(mainAxisSize: MainAxisSize.min, children: [
                    const Text('Спасибо! Отзыв записан.',
                        key: Key('thanks'), style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
                    const SizedBox(height: 16),
                    FilledButton(
                      onPressed: () => Navigator.popUntil(context, (r) => r.isFirst),
                      style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                      child: const Text('На главную'),
                    ),
                  ])
                : Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      const Text('Как вам SmartQueue?', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
                      const SizedBox(height: 12),
                      Row(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          for (var i = 1; i <= 5; i++)
                            IconButton(
                              key: Key('star$i'),
                              iconSize: 40,
                              tooltip: '$i из 5',
                              onPressed: () => setState(() => _rating = i),
                              icon: Icon(i <= _rating ? Icons.star_rounded : Icons.star_outline_rounded,
                                  color: i <= _rating ? Colors.amber : p.soft),
                            ),
                        ],
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        key: const Key('text'),
                        controller: _text,
                        maxLength: 1000,
                        maxLines: 4,
                        decoration: const InputDecoration(labelText: 'Что понравилось, что мешало (необязательно)'),
                      ),
                      if (_error != null)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 8),
                          child: Text(_error!, style: const TextStyle(color: Colors.red)),
                        ),
                      FilledButton(
                        onPressed: _rating == 0 || _sending ? null : _send,
                        style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                        child: Text(_sending ? 'Отправляю…' : 'Отправить'),
                      ),
                    ],
                  ),
          ),
        ),
      ),
    );
  }
}
