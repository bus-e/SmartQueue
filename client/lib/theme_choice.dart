import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'sun.dart';

/// Тема сайта: «авто» — по солнцу (после заката тёмная), или выбранная вручную.
/// Выбор хранится в браузере и действует на всех страницах.
enum ThemeChoice { auto, light, dark }

class ThemeChoiceController extends ValueNotifier<ThemeChoice> {
  ThemeChoiceController() : super(ThemeChoice.auto);

  static const _key = 'theme';

  ThemeMode get mode => switch (value) {
        ThemeChoice.light => ThemeMode.light,
        ThemeChoice.dark => ThemeMode.dark,
        ThemeChoice.auto => isDarkNow() ? ThemeMode.dark : ThemeMode.light,
      };

  Future<void> load() async {
    try {
      final saved = (await SharedPreferences.getInstance()).getString(_key);
      value = ThemeChoice.values.firstWhere((c) => c.name == saved, orElse: () => ThemeChoice.auto);
    } catch (_) {} // хранилище недоступно — остаётся «авто»
  }

  /// Следующий вариант по кругу: авто → светлая → тёмная → авто.
  Future<void> next() async {
    value = ThemeChoice.values[(value.index + 1) % ThemeChoice.values.length];
    try {
      await (await SharedPreferences.getInstance()).setString(_key, value.name);
    } catch (_) {}
  }
}

final themeChoice = ThemeChoiceController();

/// Кнопка в шапке: показывает текущую тему, по нажатию — следующая.
class ThemeButton extends StatelessWidget {
  const ThemeButton({super.key});

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<ThemeChoice>(
      valueListenable: themeChoice,
      builder: (context, c, _) {
        final (icon, tip) = switch (c) {
          ThemeChoice.auto => (Icons.brightness_auto_rounded, 'Тема: по солнцу'),
          ThemeChoice.light => (Icons.light_mode_rounded, 'Тема: светлая'),
          ThemeChoice.dark => (Icons.dark_mode_rounded, 'Тема: тёмная'),
        };
        return IconButton(
          key: const Key('theme'),
          tooltip: '$tip — нажми, чтобы сменить',
          icon: Icon(icon),
          onPressed: themeChoice.next,
        );
      },
    );
  }
}
