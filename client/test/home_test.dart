import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:smartqueue/main.dart';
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
}
