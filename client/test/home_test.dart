import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:smartqueue/api.dart';
import 'package:smartqueue/main.dart';
import 'package:smartqueue/screens/telegram_login.dart';
import 'package:smartqueue/session.dart';
import 'package:smartqueue/widgets/ui.dart';

/// Главная по макету: три блока — «Встать в очередь», «Создать очередь», «Мои очереди».
void main() {
  Finder joinButton() => find.widgetWithText(ArrowButton, 'Встать');

  testWidgets('три блока главной', (tester) async {
    await tester.binding.setSurfaceSize(const Size(1300, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(const SmartQueueApp());
    expect(find.text('Встать в очередь'), findsOneWidget);
    expect(find.text('Создать очередь'), findsOneWidget);
    expect(find.text('Мои очереди'), findsNWidgets(2)); // пункт меню и блок
    expect(find.text('Создать и получить QR'), findsOneWidget);
    expect(find.textContaining('Войти'), findsOneWidget); // на узком экране — просто «Войти»
  });

  testWidgets('неверный код показывает подсказку и не открывает вход', (tester) async {
    await tester.pumpWidget(const SmartQueueApp());
    await tester.enterText(find.byKey(const Key('code')), 'K0M2QX');
    await tester.ensureVisible(joinButton());
    await tester.tap(joinButton());
    await tester.pump();
    expect(find.text('Код — 6 символов, без 0, O, 1 и I'), findsOneWidget);
  });

  testWidgets('верный код без имени открывает экран входа', (tester) async {
    await tester.pumpWidget(const SmartQueueApp());
    await tester.enterText(find.byKey(const Key('code')), 'k7m 2qx');
    await tester.ensureVisible(joinButton());
    await tester.tap(joinButton());
    await tester.pumpAndSettle();
    expect(find.textContaining('K7M 2QX'), findsWidgets);
  });

  testWidgets('вход через Telegram: ссылка на бота, ждём подтверждения, токен аккаунта сохранён', (tester) async {
    SharedPreferences.setMockInitialValues({});
    var asked = 0;
    final api = ApiClient(
      baseUrl: 'http://test',
      client: MockClient((r) async {
        final body = switch (r.url.path) {
          '/api/v1/auth/telegram' => {'key': 'abc', 'link': 'https://t.me/sq_bot?start=login_abc'},
          _ => ++asked < 2
              ? {'status': 'waiting'}
              : {
                  'status': 'ok',
                  'token': 'tg-token',
                  'user': {'id': '7', 'name': 'Егор'}
                },
        };
        return http.Response.bytes(utf8.encode(jsonEncode(body)), r.method == 'POST' ? 201 : 200);
      }),
    );
    String? result;
    await tester.pumpWidget(MaterialApp(
      home: Builder(
        builder: (c) => TextButton(
          onPressed: () async => result = await TelegramLogin.show(c, api),
          child: const Text('go'),
        ),
      ),
    ));
    await tester.tap(find.text('go'));
    await tester.pump();
    await tester.pump();
    expect(find.text('Открыть Telegram'), findsOneWidget);
    expect(find.text('Ждём подтверждения в боте…'), findsOneWidget);
    await tester.pump(const Duration(seconds: 2)); // ещё ждём
    await tester.pump(const Duration(seconds: 2)); // подтвердил
    await tester.pumpAndSettle();
    expect(result, 'Егор');
    expect(api.guestToken, 'tg-token');
    expect(await Session.load(), 'tg-token');
    expect(await Session.telegramName(), 'Егор');
  });
}
