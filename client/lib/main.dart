import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';

import 'api.dart';
import 'queue_code.dart';
import 'screens/create.dart';
import 'screens/feedback.dart';
import 'screens/home.dart';
import 'screens/join.dart';
import 'screens/position.dart';
import 'screens/stub.dart';
import 'theme.dart';
import 'theme_choice.dart';

/// Адрес сервера. По умолчанию сайт обращается к API на своём же адресе (рабочая версия: nginx отдаёт
/// и сайт, и /api) — одна сборка подходит для любого домена. Для разработки, когда сайт и сервер на разных
/// портах, адрес задаётся при сборке: --dart-define=API_URL=http://127.0.0.1:8765
const _apiUrlDefine = String.fromEnvironment('API_URL');

String apiBaseUrl() {
  if (_apiUrlDefine.isNotEmpty) return _apiUrlDefine;
  return kIsWeb ? Uri.base.origin : 'http://localhost:8080';
}

final api = ApiClient(baseUrl: apiBaseUrl());

void main() {
  runApp(const SmartQueueApp());
  themeChoice.load(); // сохранённый выбор темы применяется, как только прочитан
}

class SmartQueueApp extends StatelessWidget {
  const SmartQueueApp({super.key});

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<ThemeChoice>(
      valueListenable: themeChoice,
      builder: (context, _, __) => _app(),
    );
  }

  Widget _app() {
    return MaterialApp(
      title: 'SmartQueue',
      theme: buildTheme(Brightness.light),
      darkTheme: buildTheme(Brightness.dark),
      // тема по солнцу (после заката тёмная) или выбранная вручную кнопкой в шапке
      themeMode: themeChoice.mode,
      // Маршруты повторяют карту экранов.
      routes: {
        '/': (_) => HomeScreen(api: api),
        '/create': (_) => CreateScreen(api: api),
        '/feedback': (_) => FeedbackScreen(api: api),
        '/account': (_) => const StubScreen(title: 'Аккаунт', sprint: 'после обязательного'),
      },
      onGenerateRoute: (settings) {
        final name = settings.name ?? '';
        // ссылка из QR: /q/K7M2QX
        if (name.startsWith('/q/') && QueueCode.isValid(name.substring(3))) {
          final code = QueueCode.normalize(name.substring(3));
          return MaterialPageRoute(builder: (_) => JoinScreen(api: api, code: code), settings: settings);
        }
        if (name == '/join') {
          final code = settings.arguments as String;
          return MaterialPageRoute(builder: (_) => JoinScreen(api: api, code: code), settings: settings);
        }
        if (name == '/position') {
          final code = settings.arguments as String;
          return MaterialPageRoute(builder: (_) => PositionScreen(api: api, code: code), settings: settings);
        }
        return null;
      },
    );
  }
}
