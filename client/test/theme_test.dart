import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:smartqueue/theme.dart';
import 'package:smartqueue/theme_choice.dart';

/// Контраст двух цветов по WCAG: 1 — не отличить, 21 — чёрное на белом.
double contrast(Color a, Color b) {
  final la = a.computeLuminance(), lb = b.computeLuminance();
  return (la > lb ? la + .05 : lb + .05) / (la > lb ? lb + .05 : la + .05);
}

void main() {
  test('поле ввода заметно на блоках в тёмной теме, буквы в нём читаются', () {
    const p = Palette.dark;
    for (final block in [p.wait, p.surface, p.page]) {
      expect(contrast(p.field, block), greaterThan(1.2), reason: 'фон поля сливается с блоком');
    }
    expect(contrast(p.ink, p.field), greaterThan(7)); // текст в поле — уровень AAA
    expect(contrast(Palette.light.ink, Palette.light.field), greaterThan(7));
  });

  testWidgets('кнопка темы: по солнцу → светлая → тёмная → по солнцу, выбор запоминается', (tester) async {
    SharedPreferences.setMockInitialValues({});
    themeChoice.value = ThemeChoice.auto;
    await tester.pumpWidget(ValueListenableBuilder<ThemeChoice>(
      valueListenable: themeChoice,
      builder: (_, __, ___) => MaterialApp(
        theme: buildTheme(Brightness.light),
        darkTheme: buildTheme(Brightness.dark),
        themeMode: themeChoice.mode,
        home: const Scaffold(body: ThemeButton()),
      ),
    ));
    BuildContext ctx() => tester.element(find.byType(ThemeButton));

    await tester.tap(find.byKey(const Key('theme')));
    await tester.pumpAndSettle();
    expect(themeChoice.value, ThemeChoice.light);
    expect(Theme.of(ctx()).brightness, Brightness.light);

    await tester.tap(find.byKey(const Key('theme')));
    await tester.pumpAndSettle();
    expect(Theme.of(ctx()).brightness, Brightness.dark);
    expect((await SharedPreferences.getInstance()).getString('theme'), 'dark');

    // после перезагрузки страницы выбор читается из браузера
    themeChoice.value = ThemeChoice.auto;
    await themeChoice.load();
    expect(themeChoice.value, ThemeChoice.dark);

    await tester.tap(find.byKey(const Key('theme')));
    await tester.pumpAndSettle();
    expect(themeChoice.value, ThemeChoice.auto);
  });
}
