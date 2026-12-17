import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme.dart';
import '../theme_choice.dart';

/// Общие элементы из макета интерфейса (docs/КТ3/04 Макет интерфейса.pdf):
/// логотип, верхняя панель, крупные блоки, тёмная кнопка со стрелкой, ввод кода клетками,
/// строка списка с кружком, «пилюля», кольцо-таймер.

/// Значок из точек — буква Q, как на табло.
class LogoMark extends StatelessWidget {
  const LogoMark({super.key, this.size = 26, this.color});

  final double size;
  final Color? color;

  @override
  Widget build(BuildContext context) =>
      CustomPaint(size: Size(size * .75, size), painter: _QPainter(color ?? Palette.of(context).ink));
}

class _QPainter extends CustomPainter {
  _QPainter(this.color);

  final Color color;

  static const _rows = ['01110', '10001', '10001', '10001', '10101', '10010', '01101'];

  @override
  void paint(Canvas canvas, Size size) {
    final step = size.height / 7;
    final paint = Paint()..color = color;
    for (var y = 0; y < 7; y++) {
      for (var x = 0; x < 5; x++) {
        if (_rows[y][x] == '1') canvas.drawCircle(Offset(x * step + step / 2, y * step + step / 2), step * .36, paint);
      }
    }
  }

  @override
  bool shouldRepaint(_QPainter old) => old.color != color;
}

/// Логотип: значок и «SmartQueue» (или название очереди на пульте).
class Logo extends StatelessWidget {
  const Logo({super.key, this.text = 'SmartQueue'});

  final String text;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return InkWell(
      borderRadius: BorderRadius.circular(10),
      onTap: () => Navigator.pushNamedAndRemoveUntil(context, '/', (_) => false),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        const LogoMark(),
        const SizedBox(width: 12),
        Flexible(
          child: Text(text,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: p.ink, letterSpacing: -.4)),
        ),
      ]),
    );
  }
}

/// Верхняя панель страницы: логотип слева, справа — меню или «пилюля» состояния.
class TopBar extends StatelessWidget {
  const TopBar({super.key, this.title = 'SmartQueue', this.trailing});

  final String title;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    // на телефоне длинное название очереди и плашка не помещаются в строку — плашка уходит вниз
    if (title != 'SmartQueue' && trailing != null && MediaQuery.sizeOf(context).width < 700) {
      return Padding(
        padding: const EdgeInsets.fromLTRB(4, 4, 4, 16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [Expanded(child: Logo(text: title)), const ThemeButton()]),
          const SizedBox(height: 10),
          trailing!,
        ]),
      );
    }
    return Padding(
      padding: const EdgeInsets.fromLTRB(4, 4, 4, 18),
      child: Row(children: [
        Expanded(child: Align(alignment: Alignment.centerLeft, child: Logo(text: title))),
        const ThemeButton(),
        if (trailing != null) trailing!,
      ]),
    );
  }
}

/// Каркас страницы сайта: светлый фон, белая «рамка» с отступами, ширина до 1200.
class SitePage extends StatelessWidget {
  const SitePage({super.key, required this.child, this.background});

  final Widget child;
  final Color? background;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Scaffold(
      backgroundColor: background ?? p.page,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(16, 18, 16, 28),
          child: Center(
            child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 1200), child: child),
          ),
        ),
      ),
    );
  }
}

/// Широкий экран — блоки в ряд, узкий (телефон) — друг под другом.
bool wide(BuildContext context) => MediaQuery.sizeOf(context).width >= 900;

/// Крупный блок со скруглением — «каждый своего цвета».
class Block extends StatelessWidget {
  const Block({super.key, required this.color, required this.child, this.padding = 22});

  final Color color;
  final Widget child;
  final double padding;

  @override
  Widget build(BuildContext context) => Container(
        padding: EdgeInsets.all(padding),
        decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(28)),
        child: child,
      );
}

/// Заголовок блока и подсказка под ним.
class BlockTitle extends StatelessWidget {
  const BlockTitle(this.text, {super.key, this.hint, this.color, this.trailing});

  final String text;
  final String? hint;
  final Color? color;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 14),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(
            child: Text(text, style: TextStyle(fontSize: 24, fontWeight: FontWeight.w800, color: color ?? p.ink)),
          ),
          if (trailing != null) trailing!,
        ]),
        if (hint != null) ...[
          const SizedBox(height: 4),
          Text(hint!, style: TextStyle(fontSize: 13, color: p.soft)),
        ],
      ]),
    );
  }
}

/// «Пилюля»: «в эфире · K7M2QX», «обычная», «5 человек».
class Pill extends StatelessWidget {
  const Pill(this.text, {super.key, this.color, this.background, this.dot = false});

  final String text;
  final Color? color;
  final Color? background;
  final bool dot;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final fg = color ?? p.ink;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      decoration: BoxDecoration(color: background ?? p.off, borderRadius: BorderRadius.circular(99)),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        if (dot) ...[
          Container(
              width: 7, height: 7, decoration: BoxDecoration(color: fg.withValues(alpha: .5), shape: BoxShape.circle)),
          const SizedBox(width: 7),
        ],
        Text(text, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w800, color: fg)),
      ]),
    );
  }
}

/// Тёмная кнопка со стрелкой справа: «Встать →», «Создать и получить QR →», «Вызвать следующего →».
class ArrowButton extends StatelessWidget {
  const ArrowButton(this.label, {super.key, required this.onPressed, this.color, this.foreground});

  final String label;
  final VoidCallback? onPressed;
  final Color? color;
  final Color? foreground;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final bg = color ?? p.ink;
    final fg = foreground ?? p.page;
    return FilledButton(
      onPressed: onPressed,
      style: FilledButton.styleFrom(
        backgroundColor: bg,
        foregroundColor: fg,
        disabledBackgroundColor: bg.withValues(alpha: .5),
        disabledForegroundColor: fg.withValues(alpha: .7),
        minimumSize: const Size.fromHeight(58),
        padding: const EdgeInsets.fromLTRB(20, 8, 9, 8),
        elevation: 6,
        shadowColor: bg.withValues(alpha: .45),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
      ),
      child: Row(children: [
        Expanded(
          child: FittedBox(
            fit: BoxFit.scaleDown,
            alignment: Alignment.centerLeft,
            child: Text(label, maxLines: 1, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
          ),
        ),
        const SizedBox(width: 8),
        Container(
          width: 40,
          height: 40,
          decoration: BoxDecoration(color: fg.withValues(alpha: .16), borderRadius: BorderRadius.circular(12)),
          child: Icon(Icons.arrow_forward, size: 20, color: fg),
        ),
      ]),
    );
  }
}

/// Светлая кнопка: «Выйти», «+ Записать вручную», «Подождать ещё».
class SoftButton extends StatelessWidget {
  const SoftButton(this.label, {super.key, required this.onPressed, this.icon, this.dark = false});

  final String label;
  final VoidCallback? onPressed;
  final IconData? icon;
  final bool dark; // на графитовом пульте

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final fg = dark ? Colors.white : p.ink;
    return OutlinedButton(
      onPressed: onPressed,
      style: OutlinedButton.styleFrom(
        minimumSize: const Size.fromHeight(58),
        padding: const EdgeInsets.symmetric(horizontal: 12),
        foregroundColor: fg,
        backgroundColor: dark ? Colors.white.withValues(alpha: .06) : p.surface,
        side: BorderSide(color: dark ? Colors.white.withValues(alpha: .18) : p.off, width: 1.5),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)),
      ),
      child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
        if (icon != null) ...[Icon(icon, size: 18), const SizedBox(width: 8)],
        Flexible(
          child: FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(label, maxLines: 1, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
          ),
        ),
      ]),
    );
  }
}

/// Поле с подписью сверху, как в макете.
class LabeledField extends StatelessWidget {
  const LabeledField({
    super.key,
    required this.label,
    required this.controller,
    this.hint,
    this.fieldKey,
    this.onSubmitted,
    this.color,
  });

  final String label;
  final TextEditingController controller;
  final String? hint;
  final Key? fieldKey;
  final ValueChanged<String>? onSubmitted;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Container(
      padding: const EdgeInsets.fromLTRB(14, 9, 14, 4),
      decoration: BoxDecoration(
        color: color ?? p.field,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: p.edge, width: 1.2),
      ),
      child: TextField(
        key: fieldKey,
        controller: controller,
        maxLength: 50,
        onSubmitted: onSubmitted,
        style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: p.ink),
        decoration: InputDecoration(
          labelText: label,
          hintText: hint,
          counterText: '',
          filled: false,
          isDense: true,
          border: InputBorder.none,
          floatingLabelBehavior: FloatingLabelBehavior.always,
          labelStyle: TextStyle(color: p.soft, fontWeight: FontWeight.w600),
          hintStyle: TextStyle(color: p.soft.withValues(alpha: .6), fontWeight: FontWeight.w600),
        ),
      ),
    );
  }
}

/// Ввод кода очереди клетками: 6 клеток, буквы заглавные; под клетками — невидимое поле ввода.
class CodeBoxes extends StatefulWidget {
  const CodeBoxes({super.key, required this.controller, this.onSubmitted, this.error});

  final TextEditingController controller;
  final ValueChanged<String>? onSubmitted;
  final String? error;

  @override
  State<CodeBoxes> createState() => _CodeBoxesState();
}

class _CodeBoxesState extends State<CodeBoxes> {
  final _focus = FocusNode();

  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_redraw);
    _focus.addListener(_redraw);
  }

  void _redraw() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    widget.controller.removeListener(_redraw);
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final text = widget.controller.text.replaceAll(' ', '').toUpperCase();
    final at = min(text.length, 5);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Stack(children: [
        Row(children: [
          for (var i = 0; i < 6; i++) ...[
            if (i > 0) const SizedBox(width: 8),
            Expanded(
              child: AspectRatio(
                aspectRatio: .9,
                child: Container(
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: p.field,
                    borderRadius: BorderRadius.circular(14),
                    border: _focus.hasFocus && i == at
                        ? Border.all(color: p.lead, width: 2.5)
                        : Border.all(color: p.edge, width: 1.2),
                  ),
                  // пустая клетка — бледная точка: видно, сколько символов осталось ввести
                  child: Text(i < text.length ? text[i] : '·',
                      style: TextStyle(
                          fontSize: 24, fontWeight: FontWeight.w800, color: i < text.length ? p.ink : p.soft)),
                ),
              ),
            ),
          ],
        ]),
        Positioned.fill(
          child: Opacity(
            opacity: 0,
            child: TextField(
              key: const Key('code'),
              controller: widget.controller,
              focusNode: _focus,
              showCursor: false,
              maxLength: 7,
              textCapitalization: TextCapitalization.characters,
              inputFormatters: [FilteringTextInputFormatter.allow(RegExp(r'[A-Za-z0-9 ]'))],
              decoration: const InputDecoration(counterText: '', border: InputBorder.none, filled: false),
              onSubmitted: widget.onSubmitted,
            ),
          ),
        ),
      ]),
      if (widget.error != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(widget.error!, style: const TextStyle(color: Colors.redAccent, fontSize: 13)),
        ),
    ]);
  }
}

/// Строка списка: кружок с цифрой, имя, подпись, справа — стрелка или действия.
class PersonRow extends StatelessWidget {
  const PersonRow({
    super.key,
    required this.badge,
    required this.title,
    this.subtitle,
    this.dark = false,
    this.background,
    this.badgeColor,
    this.badgeInk,
    this.subtitleColor,
    this.trailing,
    this.onTap,
    this.faded = false,
  });

  final String badge;
  final String title;
  final String? subtitle;
  final bool dark; // «Ты» — тёмная строка
  final Color? background;
  final Color? badgeColor;
  final Color? badgeInk;
  final Color? subtitleColor;
  final Widget? trailing;
  final VoidCallback? onTap;
  final bool faded;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final bg = dark ? p.ink : (background ?? p.surface);
    final fg = dark ? p.page : p.ink;
    return Opacity(
      opacity: faded ? .5 : 1,
      child: Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Material(
          color: bg,
          borderRadius: BorderRadius.circular(16),
          child: InkWell(
            borderRadius: BorderRadius.circular(16),
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(10, 9, 12, 9),
              child: Row(children: [
                CircleAvatar(
                  radius: 18,
                  backgroundColor: badgeColor ?? (dark ? p.wait : p.off),
                  child: Text(badge,
                      style: TextStyle(color: badgeInk ?? p.ink, fontWeight: FontWeight.w800, fontSize: 14)),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(title,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: fg)),
                    if (subtitle != null)
                      Text(subtitle!,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                              fontSize: 12.5,
                              fontWeight: FontWeight.w600,
                              color: subtitleColor ?? (dark ? p.page.withValues(alpha: .7) : p.soft))),
                  ]),
                ),
                if (trailing != null) trailing!,
              ]),
            ),
          ),
        ),
      ),
    );
  }
}

/// Кольцо-таймер «7'»: сколько первый уже у двери из 10 минут.
class RingTimer extends StatelessWidget {
  const RingTimer({super.key, required this.minutes, this.size = 52, this.color});

  final int minutes;
  final double size;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final c = color ?? p.next;
    return SizedBox(
      width: size,
      height: size,
      child: Stack(alignment: Alignment.center, children: [
        SizedBox.expand(
          child: CircularProgressIndicator(
            value: (minutes / 10).clamp(0, 1).toDouble(),
            strokeWidth: size / 9,
            color: c,
            backgroundColor: c.withValues(alpha: .15),
          ),
        ),
        Text("$minutes'", style: TextStyle(fontWeight: FontWeight.w800, fontSize: size / 3.6, color: p.ink)),
      ]),
    );
  }
}
