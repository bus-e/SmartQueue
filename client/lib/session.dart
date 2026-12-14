import 'package:shared_preferences/shared_preferences.dart';

/// Токен гостя сохраняется на устройстве (на сайте — в хранилище браузера),
/// чтобы после перезагрузки страницы человек снова видел своё место.
class Session {
  static const _key = 'guest_token';
  static const _tg = 'telegram_name'; // имя, если вошли через Telegram

  static Future<String?> load() async {
    try {
      return (await SharedPreferences.getInstance()).getString(_key);
    } catch (_) {
      return null; // хранилище недоступно — работаем без сохранения
    }
  }

  static Future<void> save(String token) async {
    try {
      await (await SharedPreferences.getInstance()).setString(_key, token);
    } catch (_) {}
  }

  /// Вошли через Telegram: имя для шапки сайта.
  static Future<void> saveTelegram(String token, String name) async {
    await save(token);
    try {
      await (await SharedPreferences.getInstance()).setString(_tg, name);
    } catch (_) {}
  }

  static Future<String?> telegramName() async {
    try {
      return (await SharedPreferences.getInstance()).getString(_tg);
    } catch (_) {
      return null;
    }
  }

  /// Выйти: забыть токен и имя — дальше снова гость.
  static Future<void> clear() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_key);
      await prefs.remove(_tg);
    } catch (_) {}
  }
}
