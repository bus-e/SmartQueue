import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../open/open.dart';
import '../session.dart';
import '../theme.dart';
import '../widgets/ui.dart';

/// «Войти через Telegram»: сайт берёт у сервера ключ, человек открывает бота и жмёт «Старт»,
/// бот подтверждает вход — сайт получает аккаунт Telegram и видит те же очереди, что в боте.
/// Без регистрации и без пароля; гостем по имени можно и дальше.
class TelegramLogin extends StatefulWidget {
  const TelegramLogin({super.key, required this.api, this.poll = const Duration(seconds: 2)});

  final ApiClient api;
  final Duration poll;

  /// Показать окно входа; возвращает имя, если вошли.
  static Future<String?> show(BuildContext context, ApiClient api) =>
      showDialog<String>(context: context, builder: (_) => TelegramLogin(api: api));

  @override
  State<TelegramLogin> createState() => _TelegramLoginState();
}

class _TelegramLoginState extends State<TelegramLogin> {
  String? _key;
  String? _link;
  String? _error;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _start();
  }

  Future<void> _start() async {
    try {
      final r = await widget.api.telegramStart();
      if (!mounted) return;
      setState(() {
        _key = r['key'] as String;
        _link = r['link'] as String;
      });
      _timer = Timer.periodic(widget.poll, (_) => _check());
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Нет связи с сервером');
    }
  }

  Future<void> _check() async {
    final key = _key;
    if (key == null) return;
    try {
      final name = await widget.api.telegramStatus(key);
      if (name == null || !mounted) return;
      _timer?.cancel();
      await Session.saveTelegram(widget.api.guestToken!, name);
      if (mounted) Navigator.pop(context, name);
    } on ApiError catch (e) {
      _timer?.cancel();
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      // нет связи — спросим ещё раз через пару секунд
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return AlertDialog(
      backgroundColor: p.surface,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(28)),
      title: const Text('Войти через Telegram', style: TextStyle(fontWeight: FontWeight.w800)),
      content: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 380),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(
            _error ??
                '1. Открой бота SmartQueue.\n2. Нажми «Старт» — бот подтвердит вход.\n'
                    '3. Вернись сюда: на сайте будут те же очереди, что в боте.',
            style:
                TextStyle(color: _error == null ? p.ink : Colors.redAccent, fontWeight: FontWeight.w600, height: 1.45),
          ),
          const SizedBox(height: 18),
          ArrowButton(
            'Открыть Telegram',
            color: const Color(0xFF2AABEE),
            foreground: Colors.white,
            onPressed: _link == null ? null : () => openUrl(_link!),
          ),
          if (_link != null && _error == null) ...[
            const SizedBox(height: 14),
            Row(mainAxisAlignment: MainAxisAlignment.center, children: [
              SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, color: p.soft)),
              const SizedBox(width: 10),
              Text('Ждём подтверждения в боте…', style: TextStyle(color: p.soft, fontWeight: FontWeight.w600)),
            ]),
          ],
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Отмена'))],
    );
  }
}
