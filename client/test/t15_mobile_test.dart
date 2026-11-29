import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:smartqueue/api.dart';
import 'package:smartqueue/main.dart';
import 'package:smartqueue/screens/create.dart';
import 'package:smartqueue/screens/join.dart';

/// Т15: сайт на телефоне — ширина 320 px без переполнения, кнопки не ниже 44 px.
void main() {
  Future<void> phone(WidgetTester tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
  }

  void buttonsAtLeast44(WidgetTester tester) {
    for (final type in [FilledButton, OutlinedButton]) {
      for (final e in find.byType(type).evaluate()) {
        expect(tester.getSize(find.byWidget(e.widget)).height, greaterThanOrEqualTo(44), reason: '$type');
      }
    }
  }

  final api = ApiClient(
    baseUrl: 'http://test',
    client: MockClient((r) async => http.Response.bytes(
        utf8.encode(jsonEncode({'code': 'K7M2QX', 'title': 'Очередь к 304 ауд.', 'status': 'open', 'waiting': 12})),
        200)),
  );

  testWidgets('главная на 320 px', (tester) async {
    await phone(tester);
    await tester.pumpWidget(const SmartQueueApp());
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    buttonsAtLeast44(tester);
  });

  testWidgets('вход в очередь на 320 px', (tester) async {
    await phone(tester);
    await tester.pumpWidget(MaterialApp(home: JoinScreen(api: api, code: 'K7M2QX')));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.text('Очередь к 304 ауд.'), findsOneWidget);
    buttonsAtLeast44(tester);
  });

  testWidgets('создание очереди на 320 px', (tester) async {
    await phone(tester);
    await tester.pumpWidget(MaterialApp(home: CreateScreen(api: api)));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    buttonsAtLeast44(tester);
  });
}
