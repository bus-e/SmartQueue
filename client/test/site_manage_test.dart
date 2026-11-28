import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:smartqueue/api.dart';
import 'package:smartqueue/screens/create.dart';
import 'package:smartqueue/screens/position.dart';

http.Response json(Object body, [int status = 200]) => http.Response.bytes(utf8.encode(jsonEncode(body)), status);

/// Сервер-заглушка: ответы по «МЕТОД путь», запросы записываются.
ApiClient fake(Map<String, Object> answers, List<http.Request> log, {String? token}) {
  final api = ApiClient(
    baseUrl: 'http://test',
    client: MockClient((r) async {
      log.add(r);
      final key = '${r.method} ${r.url.path.replaceFirst('/api/v1', '')}';
      final a = answers[key];
      if (a == null) {
        return json({
          'error': {'code': 'NotFound', 'message': 'нет'}
        }, 404);
      }
      return a is http.Response ? a : json(a, r.method == 'POST' ? 201 : 200);
    }),
  );
  api.guestToken = token;
  return api;
}

void main() {
  group('API: управление на сайте', () {
    test('мои очереди без входа — пусто и без запроса', () async {
      final log = <http.Request>[];
      expect(await fake({}, log).myQueues(), isEmpty);
      expect(log, isEmpty);
    });

    test('завершить очередь — PATCH со статусом closed', () async {
      final log = <http.Request>[];
      await fake({
        'PATCH /queues/K7M2QX': {'status': 'closed'}
      }, log, token: 't')
          .closeQueue('K7M2QX');
      expect(jsonDecode(log.single.body), {'status': 'closed'});
    });

    test('подписка на push уходит на сервер', () async {
      final log = <http.Request>[];
      await fake({
        'POST /me/push': {'channel': 'push'}
      }, log, token: 't')
          .addPush('{"endpoint":"x"}');
      expect(jsonDecode(log.single.body), {'subscription': '{"endpoint":"x"}'});
    });

    test('ссылка из QR ведёт на страницу очереди', () {
      final api = ApiClient(baseUrl: 'https://sq.example');
      expect(api.joinLink('K7M2QX'), 'https://sq.example/q/K7M2QX');
      expect(api.qrImage('K7M2QX').toString(), 'https://sq.example/api/v1/queues/K7M2QX/qr.png');
    });
  });

  group('Создание очереди', () {
    testWidgets('без названия — подсказка', (tester) async {
      await tester.pumpWidget(MaterialApp(home: CreateScreen(api: fake({}, []))));
      await tester.tap(find.text('Создать и получить QR'));
      await tester.pump();
      expect(find.text('Как назвать очередь?'), findsOneWidget);
    });

    testWidgets('создаёт очередь и показывает код и QR', (tester) async {
      SharedPreferences.setMockInitialValues({});
      final log = <http.Request>[];
      final api = fake({
        'POST /auth/guest': {
          'token': 'tok',
          'user': {'id': '1', 'name': 'Егор'}
        },
        'POST /queues': {'code': 'K7M2QX', 'title': 'Зачёт', 'type': 'regular', 'status': 'open', 'waiting': 1},
      }, log);
      await tester.pumpWidget(MaterialApp(home: CreateScreen(api: api)));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('title')), 'Зачёт');
      await tester.enterText(find.byKey(const Key('creator')), 'Егор');
      await tester.tap(find.byTooltip('Больше'));
      await tester.tap(find.text('Создать и получить QR'));
      await tester.pumpAndSettle();
      expect(find.text('K7M 2QX'), findsOneWidget);
      expect(find.text('Скопировать ссылку'), findsOneWidget);
      final body = jsonDecode(log.last.body) as Map;
      expect(body['notify_before'], 3);
      expect(log.last.headers['X-Guest-Token'], 'tok');
    });
  });

  group('Моё место: управление', () {
    Map<String, Object> server({required String role, required bool first}) => {
          'GET /queues/K7M2QX': {'code': 'K7M2QX', 'title': 'Зачёт', 'type': 'regular', 'status': 'open', 'waiting': 3},
          'GET /queues/K7M2QX/entries/me': {
            'id': 1,
            'position': first ? 1 : 3,
            'ahead': first ? 0 : 2,
            'can_next': first,
            'eta_minutes': first ? 0 : 8,
            'status': 'waiting',
            'is_me': true,
          },
          'GET /me/queues': [
            {'code': 'K7M2QX', 'role': role, 'status': 'open', 'title': 'Зачёт', 'waiting': 3}
          ],
          'GET /queues/K7M2QX/entries': [
            {'id': 1, 'position': 1, 'status': 'waiting', 'is_me': first, 'name': 'Егор'},
            {'id': 2, 'position': 2, 'status': 'waiting', 'is_me': false, 'name': 'Анна'},
            {'id': 3, 'position': 3, 'status': 'waiting', 'is_me': !first, 'name': 'Илья'},
          ],
          'GET /me/notifications': [
            {'title': 'Зачёт', 'text': 'Вы первый — заходите.', 'type': 'first'}
          ],
          'PATCH /entries/2': {'id': 2, 'status': 'removed', 'code': 'K7M2QX'},
        };

    testWidgets('первый видит «Убрать» у других и «Завершить очередь» как создатель', (tester) async {
      SharedPreferences.setMockInitialValues({'guest_token': 'tok'});
      await tester.binding.setSurfaceSize(const Size(800, 1600));
      final log = <http.Request>[];
      final api = fake(server(role: 'creator', first: true), log, token: 'tok');
      await tester.pumpWidget(MaterialApp(home: PositionScreen(api: api, code: 'K7M2QX')));
      await tester.pump(const Duration(milliseconds: 100));
      await tester.pump();
      expect(find.byTooltip('Убрать — не пришёл'), findsNWidgets(2));
      expect(find.text('Завершить очередь'), findsOneWidget);
      expect(find.text('Зачёт: Вы первый — заходите.'), findsOneWidget);

      await tester.tap(find.byTooltip('Убрать — не пришёл').first);
      await tester.pump();
      expect(log.any((r) => r.method == 'PATCH' && r.url.path.endsWith('/entries/2')), isTrue);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('третий видит время ожидания и не может убирать', (tester) async {
      SharedPreferences.setMockInitialValues({'guest_token': 'tok'});
      await tester.binding.setSurfaceSize(const Size(800, 1600));
      final api = fake(server(role: 'creator', first: false)..['GET /me/queues'] = [], [], token: 'tok');
      await tester.pumpWidget(MaterialApp(home: PositionScreen(api: api, code: 'K7M2QX')));
      await tester.pump(const Duration(milliseconds: 100));
      await tester.pump();
      expect(find.text('Примерно 8 мин.'), findsOneWidget);
      expect(find.byTooltip('Убрать — не пришёл'), findsNothing);
      expect(find.text('Завершить очередь'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    });
  });
}
