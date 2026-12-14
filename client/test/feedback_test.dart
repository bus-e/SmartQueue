import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:smartqueue/api.dart';
import 'package:smartqueue/main.dart';
import 'package:smartqueue/screens/feedback.dart';

http.Response json(Object body, [int status = 200]) => http.Response.bytes(utf8.encode(jsonEncode(body)), status);

ApiClient fake(List<http.Request> log, {String? token, int status = 201}) {
  final api = ApiClient(
    baseUrl: 'http://test',
    client: MockClient((r) async {
      log.add(r);
      if (r.url.path == '/api/v1/auth/guest') {
        return json({
          'token': 'tok',
          'user': {'id': '1', 'name': 'Гость'}
        }, 201);
      }
      if (status >= 400) {
        return json({
          'error': {'code': 'ValidationError', 'message': 'rating: неверная оценка'}
        }, status);
      }
      return json({'id': 1, 'rating': 4, 'text': ''}, status);
    }),
  );
  api.guestToken = token;
  return api;
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  test('API: отзыв без входа — сначала гость, потом POST /feedback с источником site', () async {
    final log = <http.Request>[];
    await fake(log).feedback(5, '  удобно  ');
    expect(log.map((r) => r.url.path), ['/api/v1/auth/guest', '/api/v1/feedback']);
    expect(jsonDecode(log.last.body), {'rating': 5, 'text': 'удобно', 'source': 'site'});
    expect(log.last.headers['X-Guest-Token'], 'tok');
  });

  testWidgets('без оценки кнопка «Отправить» неактивна', (tester) async {
    await tester.pumpWidget(MaterialApp(home: FeedbackScreen(api: fake([]))));
    final button = tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Отправить'));
    expect(button.onPressed, isNull);
  });

  testWidgets('оценка и текст уходят на сервер, показано «Спасибо»', (tester) async {
    final log = <http.Request>[];
    await tester.pumpWidget(MaterialApp(home: FeedbackScreen(api: fake(log, token: 't'))));
    await tester.tap(find.byKey(const Key('star4')));
    await tester.enterText(find.byKey(const Key('text')), 'Хочу видеть время ожидания');
    await tester.pump();
    await tester.tap(find.text('Отправить'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('thanks')), findsOneWidget);
    expect(jsonDecode(log.single.body), {'rating': 4, 'text': 'Хочу видеть время ожидания', 'source': 'site'});
  });

  testWidgets('ошибка сервера показана, форма остаётся', (tester) async {
    await tester.pumpWidget(MaterialApp(home: FeedbackScreen(api: fake([], token: 't', status: 422))));
    await tester.tap(find.byKey(const Key('star2')));
    await tester.pump();
    await tester.tap(find.text('Отправить'));
    await tester.pumpAndSettle();
    expect(find.text('rating: неверная оценка'), findsOneWidget);
    expect(find.byKey(const Key('thanks')), findsNothing);
  });

  testWidgets('с главной открывается экран отзыва', (tester) async {
    await tester.pumpWidget(const SmartQueueApp());
    await tester.ensureVisible(find.text('Оставить отзыв о SmartQueue'));
    await tester.tap(find.text('Оставить отзыв о SmartQueue'));
    await tester.pumpAndSettle();
    expect(find.text('Как вам SmartQueue?'), findsOneWidget);
  });
}
