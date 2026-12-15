import 'package:flutter/material.dart';

import '../api.dart';
import '../queue_code.dart';
import '../session.dart';
import '../theme.dart';
import '../widgets/ui.dart';
import 'create.dart';
import 'telegram_login.dart';

/// «третий», «четвёртый» — как в макете «Ты третий».
String ordinalWord(int n) {
  const m = {
    1: 'первый',
    2: 'второй',
    3: 'третий',
    4: 'четвёртый',
    5: 'пятый',
    6: 'шестой',
    7: 'седьмой',
    8: 'восьмой',
    9: 'девятый',
    10: 'десятый'
  };
  return m[n] ?? '$n-й';
}

/// Главная по макету: три крупных блока — встать, создать, мои очереди. Каждый своего цвета.
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, this.api});

  final ApiClient? api;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final _code = TextEditingController();
  final _name = TextEditingController();
  final _joinKey = GlobalKey();
  final _createKey = GlobalKey();
  final _mineKey = GlobalKey();
  String? _error;
  bool _busy = false;
  bool _hasToken = false;
  String? _tgName; // вошли через Telegram — имя в шапке
  List<Map<String, dynamic>> _mine = const [];

  @override
  void initState() {
    super.initState();
    _loadMine();
  }

  /// Очереди, где я стою или которыми управляю, — по токену из этого браузера.
  Future<void> _loadMine() async {
    final api = widget.api;
    if (api == null) return;
    try {
      api.guestToken ??= await Session.load();
      final tg = await Session.telegramName();
      if (mounted) {
        setState(() {
          _hasToken = api.guestToken != null;
          _tgName = tg;
        });
      }
      final mine = await api.myQueues();
      if (mounted) setState(() => _mine = mine);
    } catch (_) {
      // нет связи — список просто не показываем
    }
  }

  Future<void> _join() async {
    if (!QueueCode.isValid(_code.text)) {
      setState(() => _error = 'Код — 6 символов, без 0, O, 1 и I');
      return;
    }
    final code = QueueCode.normalize(_code.text);
    final api = widget.api;
    // без имени и без сохранённого входа — на страницу очереди, там спросим имя
    if (api == null || (api.guestToken == null && _name.text.trim().isEmpty)) {
      Navigator.pushNamed(context, '/join', arguments: code);
      return;
    }
    setState(() => _busy = true);
    try {
      await api.join(code, _name.text.trim());
      await Session.save(api.guestToken!);
      if (mounted) Navigator.pushNamed(context, '/position', arguments: code).then((_) => _loadMine());
    } on ApiError catch (e) {
      setState(() => _error = e.message);
    } catch (_) {
      setState(() => _error = 'Нет связи с сервером');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _login() async {
    final api = widget.api;
    if (api == null) return;
    final name = await TelegramLogin.show(context, api);
    if (name == null || !mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Вход через Telegram: $name')));
    await _loadMine();
  }

  Future<void> _logout() async {
    await Session.clear();
    widget.api?.guestToken = null;
    setState(() {
      _tgName = null;
      _hasToken = false;
      _mine = const [];
    });
  }

  void _scroll(GlobalKey key) {
    final c = key.currentContext;
    if (c != null) Scrollable.ensureVisible(c, duration: const Duration(milliseconds: 300));
  }

  @override
  void dispose() {
    _code.dispose();
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final isWide = wide(context);
    final api = widget.api;

    final join = Block(
      key: _joinKey,
      color: p.wait,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const BlockTitle('Встать в очередь', hint: 'Код написан на двери, рядом с QR'),
        CodeBoxes(controller: _code, error: _error, onSubmitted: (_) => _join()),
        const SizedBox(height: 12),
        if (!_hasToken) ...[
          LabeledField(
              label: 'Имя в очереди', controller: _name, fieldKey: const Key('name'), onSubmitted: (_) => _join()),
          const SizedBox(height: 12),
        ],
        ArrowButton(_busy ? 'Встаём…' : 'Встать', onPressed: _busy ? null : _join),
      ]),
    );

    final create = Block(
      key: _createKey,
      color: p.surface,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const BlockTitle('Создать очередь'),
        if (api != null)
          CreateForm(
            api: api,
            onCreated: (q) => Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => CreateScreen(api: api, created: q)),
            ).then((_) => _loadMine()),
          ),
      ]),
    );

    final mine = Block(
      key: _mineKey,
      color: p.mine,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const BlockTitle('Мои очереди'),
        if (_mine.isEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Text('Здесь появятся очереди, где ты стоишь или которыми управляешь.',
                style: TextStyle(color: p.soft, fontWeight: FontWeight.w600)),
          ),
        for (final q in _mine) _MyQueue(q, onBack: _loadMine),
        const SizedBox(height: 8),
        Text('Те же очереди, что в боте и в приложении.',
            style: TextStyle(color: p.soft, fontSize: 13, fontWeight: FontWeight.w600)),
      ]),
    );

    final items = [
      _NavItem('Встать', selected: true, onTap: () => _scroll(_joinKey)),
      _NavItem('Создать', onTap: () => _scroll(_createKey)),
      _NavItem('Мои очереди', onTap: () => _scroll(_mineKey)),
    ];
    final account = Builder(builder: (_) {
      if (_tgName == null) {
        return FilledButton(
          onPressed: _login,
          style: FilledButton.styleFrom(
            backgroundColor: p.ink,
            foregroundColor: p.page,
            minimumSize: const Size(0, 44),
            padding: const EdgeInsets.symmetric(horizontal: 18),
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
          ),
          child: Text(isWide ? 'Войти через Telegram' : 'Войти', style: const TextStyle(fontWeight: FontWeight.w800)),
        );
      }
      return PopupMenuButton<String>(
        tooltip: 'Аккаунт',
        onSelected: (_) => _logout(),
        itemBuilder: (_) => const [PopupMenuItem(value: 'out', child: Text('Выйти из аккаунта'))],
        child: Container(
          height: 44,
          padding: const EdgeInsets.fromLTRB(6, 0, 14, 0),
          decoration: BoxDecoration(color: p.surface, borderRadius: BorderRadius.circular(14)),
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            CircleAvatar(
              radius: 16,
              backgroundColor: p.ink,
              child: Text(_tgName!.characters.first.toUpperCase(),
                  style: TextStyle(color: p.page, fontWeight: FontWeight.w800)),
            ),
            const SizedBox(width: 8),
            ConstrainedBox(
              constraints: BoxConstraints(maxWidth: isWide ? 220 : 110),
              child: Text(_tgName!,
                  overflow: TextOverflow.ellipsis, style: TextStyle(fontWeight: FontWeight.w800, color: p.ink)),
            ),
          ]),
        ),
      );
    });

    return SitePage(
      child: Container(
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(color: p.page, borderRadius: BorderRadius.circular(30)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (isWide)
            TopBar(
                trailing: Row(mainAxisSize: MainAxisSize.min, children: [...items, const SizedBox(width: 10), account]))
          else ...[
            TopBar(trailing: account),
            Row(children: [
              Expanded(flex: 4, child: items[0]),
              Expanded(flex: 4, child: items[1]),
              Expanded(flex: 5, child: items[2]),
            ]),
            const SizedBox(height: 14),
          ],
          if (isWide)
            IntrinsicHeight(
              child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Expanded(flex: 10, child: join),
                const SizedBox(width: 16),
                Expanded(flex: 9, child: create),
                const SizedBox(width: 16),
                Expanded(flex: 9, child: mine),
              ]),
            )
          else ...[
            join,
            const SizedBox(height: 14),
            mine,
            const SizedBox(height: 14),
            create,
          ],
          const SizedBox(height: 10),
          Center(
            child: TextButton(
              onPressed: () => Navigator.pushNamed(context, '/feedback'),
              child: const Text('Оставить отзыв о SmartQueue', style: TextStyle(fontWeight: FontWeight.w700)),
            ),
          ),
        ]),
      ),
    );
  }
}

class _NavItem extends StatelessWidget {
  const _NavItem(this.label, {required this.onTap, this.selected = false});

  final String label;
  final VoidCallback onTap;
  final bool selected;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return TextButton(
      onPressed: onTap,
      style: TextButton.styleFrom(
        backgroundColor: selected ? p.surface : Colors.transparent,
        foregroundColor: selected ? p.ink : p.soft,
        minimumSize: const Size(0, 44),
        padding: EdgeInsets.symmetric(horizontal: wide(context) ? 16 : 8),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      ),
      child: FittedBox(
        fit: BoxFit.scaleDown,
        child: Text(label, maxLines: 1, style: const TextStyle(fontWeight: FontWeight.w800)),
      ),
    );
  }
}

class _MyQueue extends StatelessWidget {
  const _MyQueue(this.q, {required this.onBack});

  final Map<String, dynamic> q;
  final VoidCallback onBack;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final me = q['me'] as Map<String, dynamic>?;
    final role = q['role'] as String?;
    final closed = q['status'] == 'closed';
    final pos = me?['position'] as int?;
    final staff = role == 'owner' || role == 'operator';
    final sub = closed
        ? 'закрыта'
        : staff
            ? 'ты оператор · ждут ${q['waiting']}'
            : pos != null
                ? 'ты ${ordinalWord(pos)}'
                : 'ждут ${q['waiting']}';
    return PersonRow(
      badge: closed ? '✓' : (staff ? '' : '${pos ?? '·'}'),
      badgeColor: staff && !closed ? p.ink : (closed ? p.off : p.wait),
      title: q['title'] as String,
      subtitle: sub,
      faded: closed,
      background: closed ? p.surface.withValues(alpha: .5) : p.surface,
      trailing: closed ? null : Icon(Icons.arrow_forward, size: 18, color: p.ink),
      onTap: () => Navigator.pushNamed(context, '/position', arguments: q['code']).then((_) => onBack()),
    )._withIcon(staff && !closed ? Icon(Icons.coffee_rounded, size: 18, color: p.page) : null);
  }
}

extension on PersonRow {
  /// Вместо цифры в кружке — значок (оператор).
  Widget _withIcon(Widget? icon) => icon == null
      ? this
      : Stack(children: [
          this,
          Positioned(left: 10, top: 0, bottom: 8, child: SizedBox(width: 36, child: Center(child: icon))),
        ]);
}
