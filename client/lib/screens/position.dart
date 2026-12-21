import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../api.dart';
import '../push/push.dart';
import '../queue_code.dart';
import '../session.dart';
import '../theme.dart';
import '../open/open.dart';
import '../widgets/dot_number.dart';
import '../widgets/ui.dart';
import 'home.dart' show ordinalWord;

/// «Моё место» по макету: слева — номер из точек на цветном фоне (цвет = состояние), справа — живая очередь
/// и таймер передачи управления. Владельцу и оператору бизнес-очереди — пульт: вызов, «пришла / не пришла»,
/// запись вручную, номер для экрана у стойки.
/// Сервер по WebSocket сообщает об изменении очереди — место обновляется сразу (тест Т4: не позже 2 с).
/// Если соединение оборвалось, место обновляется опросом раз в 10 секунд.
class PositionScreen extends StatefulWidget {
  const PositionScreen({super.key, required this.api, required this.code, this.refresh = const Duration(seconds: 10)});

  final ApiClient api;
  final String code;
  final Duration refresh;

  @override
  State<PositionScreen> createState() => _PositionScreenState();
}

class _PositionScreenState extends State<PositionScreen> {
  Map<String, dynamic>? _queue;
  Map<String, dynamic>? _me;
  String? _role; // creator, owner, operator или null
  String? _pushKey; // ключ сервера для push; null — push не настроен
  bool _pushOn = false;
  List<Map<String, dynamic>> _entries = const [];
  Map<String, dynamic>? _ops; // операторы бизнес-очереди
  String? _error;
  Timer? _timer;
  WebSocketChannel? _ws;
  StreamSubscription<dynamic>? _events;

  @override
  void initState() {
    super.initState();
    _load();
    _listen();
    _timer = Timer.periodic(widget.refresh, (_) => _load());
    if (pushSupported) {
      widget.api.pushKey().then((k) {
        if (mounted) setState(() => _pushKey = k);
      }).catchError((_) {});
    }
  }

  void _listen() {
    try {
      _ws = WebSocketChannel.connect(widget.api.events(widget.code));
      _events = _ws!.stream.listen((_) => _load(), onError: (_) {}, cancelOnError: true);
    } catch (_) {
      // без WebSocket остаётся опрос
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _events?.cancel();
    _ws?.sink.close();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      widget.api.guestToken ??= await Session.load();
      final q = await widget.api.queue(widget.code);
      final me = await widget.api.me(widget.code);
      final mine = await widget.api.myQueues();
      final role = mine.where((x) => x['code'] == q['code']).map((x) => x['role'] as String?).firstOrNull;
      final staff = role == 'owner' || role == 'operator';
      final list = me == null && !staff ? <Map<String, dynamic>>[] : await widget.api.entries(widget.code);
      final notes = await widget.api.notifications();
      Map<String, dynamic>? ops;
      if (staff) {
        try {
          ops = await widget.api.operators(widget.code);
        } catch (_) {}
      }
      if (!mounted) return;
      setState(() {
        _queue = q;
        _me = me;
        _role = role;
        _entries = list;
        _ops = ops;
        _error = null;
      });
      for (final n in notes) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text('${n['title']}: ${n['text']}'),
          duration: const Duration(seconds: 8),
        ));
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Нет связи с сервером — пробуем ещё раз');
    }
  }

  Future<void> _enablePush() async {
    final key = _pushKey;
    if (key == null) return;
    final sub = await subscribePush(key);
    if (sub == null) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('Уведомления не разрешены в браузере')));
      }
      return;
    }
    try {
      await widget.api.addPush(sub);
      if (mounted) setState(() => _pushOn = true);
    } on ApiError catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  Future<void> _close() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Завершить очередь?'),
        content: const Text('Все, кто стоит, получат уведомление, встать в очередь будет нельзя.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Отмена')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Завершить')),
        ],
      ),
    );
    if (ok != true) return;
    try {
      await widget.api.closeQueue(widget.code);
      await _load();
    } on ApiError catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  Future<void> _act(int id, String status) async {
    try {
      await widget.api.setStatus(id, status);
      if (status == 'left' && mounted) {
        Navigator.pushNamedAndRemoveUntil(context, '/', (_) => false);
        return;
      }
      await _load();
    } on ApiError catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  Future<void> _callNext() async {
    try {
      final e = await widget.api.callNext(widget.code);
      await _load();
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Вызвали №${e['number']} ${e['name'] ?? ''}'.trim())));
      }
    } on ApiError catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  Future<void> _addManual() async {
    final name = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Записать вручную'),
        content: TextField(
          key: const Key('manual'),
          controller: name,
          autofocus: true,
          maxLength: 50,
          decoration: const InputDecoration(labelText: 'Имя', hintText: 'Гость у стойки'),
          onSubmitted: (_) => Navigator.pop(c, true),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Отмена')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Записать')),
        ],
      ),
    );
    final text = name.text.trim();
    name.dispose();
    if (ok != true) return;
    try {
      await widget.api.addManual(widget.code, text.isEmpty ? 'Гость у стойки' : text);
      await _load();
    } on ApiError catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  void _snack(String text) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));

  @override
  Widget build(BuildContext context) {
    final staff = _role == 'owner' || _role == 'operator';
    if (staff && _queue?['type'] == 'business') return _console(context);
    return _participant(context);
  }

  // ---------------------------------------------------------------- участник
  Widget _participant(BuildContext context) {
    final p = Palette.of(context);
    final q = _queue;
    final me = _me;
    final pos = me?['position'] as int?;
    final canNext = me?['can_next'] == true;
    final takeAt = me?['take_over_at'] as String?;
    final takeTime = takeAt == null ? null : DateTime.parse(takeAt);
    final canTake = takeTime != null && takeTime.isBefore(DateTime.now().toUtc());
    final open = q?['status'] == 'open';
    final regular = q?['type'] != 'business';
    // убрать не пришедшего может управляющий: первый в обычной очереди, владелец или оператор
    final manager = open && (canNext || _role == 'owner' || _role == 'operator');
    final canClose = open && (_role == 'creator' || _role == 'owner');
    final eta = me?['eta_minutes'] as int?;
    final notify = (q?['notify_before'] as int?) ?? 1;

    // цвет экрана = состояние
    final (bg, accent, title) = switch ((pos, canNext, q?['status'])) {
      (_, _, 'closed') => (p.surface, p.soft, 'Очередь завершена'),
      (1, true, _) => (p.leadBg, p.lead, 'Твоя очередь'),
      (1, false, _) => (p.nextBg, p.next, 'Ты первый'),
      (2, _, _) => (p.nextBg, p.next, 'Ты следующий'),
      (int n, _, _) => (p.wait, p.ink, 'Ты ${ordinalWord(n)}'),
      _ => (p.wait, p.soft, me == null && q != null ? 'Ты не в очереди' : '…'),
    };
    final hint = switch ((pos, canNext)) {
      (1, true) => 'Зайди. Когда выйдешь — нажми «Следующий», и очередь сдвинется у всех.',
      (1, false) => 'Тебя скоро вызовут.',
      (2, _) => regular
          ? 'Перед тобой только ${q?['now_serving'] ?? 'один человек'}. Подходи к двери.'
          : 'Подходи к стойке — ты следующий.',
      (int _, _) => 'Напомним, когда перед тобой останется ${_few(notify)}.',
      _ => open ? 'Встань в очередь — место появится здесь.' : '',
    };

    final number = Column(children: [
      Row(children: [
        Expanded(
          child: Text(q?['title'] as String? ?? 'Очередь ${QueueCode.pretty(widget.code)}',
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: p.ink)),
        ),
        Pill(regular ? 'обычная' : 'бизнес'),
      ]),
      const SizedBox(height: 22),
      if (pos != null)
        DotNumber(pos.toString().padLeft(2, '0'), cell: 15, color: accent == p.soft ? p.ink : accent)
      else
        DotNumber('--', cell: 15, color: p.soft),
      const SizedBox(height: 16),
      Text(title,
          key: const Key('state'),
          textAlign: TextAlign.center,
          style: TextStyle(fontSize: 30, fontWeight: FontWeight.w800, color: accent == p.soft ? p.ink : accent)),
      const SizedBox(height: 6),
      Text(hint, textAlign: TextAlign.center, style: TextStyle(color: p.soft, fontWeight: FontWeight.w600)),
      // примерное время ожидания — крупно, в цвете состояния (замечание #17)
      if (eta != null && eta > 0)
        Padding(
          padding: const EdgeInsets.only(top: 10),
          child: Text.rich(
            TextSpan(children: [
              TextSpan(text: 'Ждать примерно\n', style: TextStyle(color: p.soft, fontWeight: FontWeight.w600)),
              TextSpan(
                  text: '$eta мин.',
                  style:
                      TextStyle(fontSize: 26, fontWeight: FontWeight.w800, color: accent == p.soft ? p.ink : accent)),
            ]),
            key: const Key('eta'),
            textAlign: TextAlign.center,
          ),
        ),
      if (_error != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(_error!, textAlign: TextAlign.center, style: const TextStyle(color: Colors.redAccent)),
        ),
      const SizedBox(height: 20),
      if (canNext) ...[
        ArrowButton('Следующий',
            color: p.lead, foreground: Colors.white, onPressed: () => _act(me!['id'] as int, 'served')),
        const SizedBox(height: 10),
      ],
      if (canTake) ...[
        ArrowButton('Забрать управление',
            color: p.next, foreground: Colors.white, onPressed: () => _act(me!['first_id'] as int, 'removed')),
        const SizedBox(height: 10),
        SoftButton('Подождать ещё', onPressed: _load),
        const SizedBox(height: 10),
      ],
      if (open && me == null && q != null) ...[
        ArrowButton('Встать в очередь',
            onPressed: () => Navigator.pushReplacementNamed(context, '/join', arguments: widget.code)),
        const SizedBox(height: 10),
      ],
      if (open && me != null)
        Row(children: [
          Expanded(
            child: SoftButton('Позвать друга', icon: Icons.add, onPressed: () async {
              await Clipboard.setData(ClipboardData(text: widget.api.joinLink(widget.code)));
              _snack('Ссылка на очередь скопирована — отправь другу');
            }),
          ),
          const SizedBox(width: 10),
          Expanded(child: SoftButton('Выйти', onPressed: () => _act(me['id'] as int, 'left'))),
        ]),
      if (open && me != null && _pushKey != null && !_pushOn) ...[
        const SizedBox(height: 10),
        SoftButton('Уведомлять, даже если вкладка закрыта',
            icon: Icons.notifications_active_outlined, onPressed: _enablePush),
      ],
      if (canClose)
        TextButton(
          onPressed: _close,
          style: TextButton.styleFrom(foregroundColor: Colors.redAccent),
          child: const Text('Завершить очередь'),
        ),
    ]);

    // кто сейчас у двери и сколько он там — для таймера передачи управления
    Widget? timer;
    if (regular && takeTime != null && !canTake) {
      final left = takeTime.difference(DateTime.now().toUtc()).inMinutes + 1;
      final at = (10 - left).clamp(0, 10);
      final first = q?['now_serving'] ?? 'Первый';
      timer = Container(
        margin: const EdgeInsets.only(top: 6),
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(color: p.page, borderRadius: BorderRadius.circular(18)),
        child: Row(children: [
          RingTimer(minutes: at),
          const SizedBox(width: 14),
          Expanded(
            child: Text.rich(
                TextSpan(children: [
                  TextSpan(text: '$first у двери $at мин.\n', style: const TextStyle(fontWeight: FontWeight.w800)),
                  TextSpan(
                      text: 'Через $left мин. ты сможешь забрать управление, если первый забыл нажать «Следующий».'),
                ]),
                style: TextStyle(color: p.ink, fontSize: 13.5, fontWeight: FontWeight.w600)),
          ),
        ]),
      );
    }

    final waiting = _entries.where((e) => e['status'] == 'waiting').length;
    final list = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      BlockTitle('Кто в очереди', trailing: Pill(_people(waiting))),
      if (_entries.isEmpty)
        Text(me == null ? 'Список видят те, кто стоит в очереди.' : 'Пока никого.',
            style: TextStyle(color: p.soft, fontWeight: FontWeight.w600)),
      for (final e in _entries)
        _row(context, e, regular,
            onRemove: manager && e['is_me'] != true ? () => _act(e['id'] as int, 'removed') : null),
      if (timer != null) timer,
    ]);

    final left = Block(color: bg, child: number);
    final right = Block(color: p.surface, child: list);
    return SitePage(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        TopBar(
          trailing: Pill(open ? 'в эфире · ${widget.code}' : 'завершена · ${widget.code}',
              dot: true, color: open ? p.next : p.soft, background: p.surface),
        ),
        if (wide(context))
          IntrinsicHeight(
            child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Expanded(child: left),
              const SizedBox(width: 16),
              Expanded(child: right),
            ]),
          )
        else ...[left, const SizedBox(height: 14), right],
      ]),
    );
  }

  Widget _row(BuildContext context, Map<String, dynamic> e, bool regular, {VoidCallback? onRemove}) {
    final p = Palette.of(context);
    final mine = e['is_me'] == true;
    final pos = e['position'] as int?;
    final name = e['name'] as String? ?? 'Участник';
    final called = e['status'] == 'called';
    final remove = onRemove == null
        ? null
        : IconButton(
            tooltip: 'Убрать из очереди',
            icon: Icon(Icons.person_remove_outlined, color: mine ? p.page : p.soft),
            onPressed: onRemove,
          );
    if (mine) {
      return PersonRow(
        dark: true,
        badge: '${pos ?? e['number']}',
        title: 'Ты',
        subtitle: called ? 'тебя вызывают' : name,
        trailing: remove,
      );
    }
    final (sub, bg, badgeBg, badgeInk, subColor) = switch ((called, pos)) {
      (true, _) => ('вызвали', p.nextBg, p.next, Colors.white, p.next),
      (_, 1) when regular => ('у двери · управляет очередью', p.leadBg, p.lead, Colors.white, p.lead),
      (_, 2) => ('на очереди', p.page, p.surface, p.ink, p.soft),
      _ => ('в очереди с ${_hhmm(e['joined_at'] as String?)}', p.page, p.surface, p.ink, p.soft),
    };
    return PersonRow(
      badge: '${pos ?? e['number']}',
      title: name,
      subtitle: sub,
      background: bg,
      badgeColor: badgeBg,
      badgeInk: badgeInk,
      subtitleColor: subColor,
      trailing: remove,
    );
  }

  // ---------------------------------------------------------------- пульт оператора
  Widget _console(BuildContext context) {
    final p = Palette.of(context);
    final q = _queue!;
    final open = q['status'] == 'open';
    final called = _entries.where((e) => e['status'] == 'called').toList();
    final waiting = _entries.where((e) => e['status'] == 'waiting').toList();
    final now = called.isEmpty ? null : called.last;
    final nextNo = waiting.isEmpty ? null : waiting.first['number'];
    final ops = (_ops?['operators'] as List?)?.map((o) => (o as Map)['name'] as String).join(', ') ?? '—';
    final invite = _ops?['invite_link'] as String?;
    const sources = {'bot': 'через бота', 'site': 'сайт', 'app': 'приложение', 'operator': 'записан вручную'};

    Widget row(Map<String, dynamic> e) {
      final isCalled = e['status'] == 'called';
      final narrow = MediaQuery.sizeOf(context).width < 520;
      final small = (String label, VoidCallback onTap, {bool green = false}) => Padding(
            padding: EdgeInsets.only(left: narrow ? 0 : 6, right: narrow ? 6 : 0),
            child: FilledButton(
              onPressed: onTap,
              style: FilledButton.styleFrom(
                backgroundColor: green ? p.next : p.surface,
                foregroundColor: green ? Colors.white : p.ink,
                minimumSize: const Size(0, 40),
                padding: const EdgeInsets.symmetric(horizontal: 14),
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
              ),
              child: FittedBox(
                fit: BoxFit.scaleDown,
                child: Text(label, maxLines: 1, style: const TextStyle(fontWeight: FontWeight.w800)),
              ),
            ),
          );
      return Container(
        margin: const EdgeInsets.only(bottom: 8),
        padding: const EdgeInsets.fromLTRB(16, 10, 10, 10),
        decoration: BoxDecoration(color: isCalled ? p.nextBg : p.page, borderRadius: BorderRadius.circular(16)),
        child: Builder(builder: (_) {
          final buttons = [
            if (isCalled) ...[
              small('На месте', () => _act(e['id'] as int, 'served'), green: true),
              small('Нет на месте', () => _act(e['id'] as int, 'removed')),
            ] else
              small('Убрать', () => _act(e['id'] as int, 'removed')),
          ];
          final who = Row(children: [
            SizedBox(
              width: narrow ? 40 : 52,
              child: Text('${e['number']}',
                  style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: isCalled ? p.next : p.ink)),
            ),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(e['name'] as String? ?? 'Участник',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: p.ink)),
                Text(isCalled ? 'вызвали · ${sources[e['source']] ?? ''}' : sources[e['source']] ?? '',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600, color: p.soft)),
              ]),
            ),
            if (!narrow || !isCalled) ...buttons,
          ]);
          if (!narrow || !isCalled) return who;
          // телефон: «На месте / Нет на месте» под именем вызванного
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            who,
            const SizedBox(height: 8),
            Padding(
              padding: const EdgeInsets.only(left: 40),
              child: Row(children: [for (final b in buttons) Expanded(child: b)]),
            ),
          ]);
        }),
      );
    }

    final queue = Block(
      color: p.surface,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const BlockTitle('Очередь'),
        if (_entries.isEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Text('Пока никого. Повесь QR у стойки или запиши гостя вручную.',
                style: TextStyle(color: p.soft, fontWeight: FontWeight.w600)),
          ),
        for (final e in _entries) row(e),
        const SizedBox(height: 8),
        if (open)
          wide(context)
              ? Row(children: [
                  Expanded(child: _callButton(p, nextNo)),
                  const SizedBox(width: 10),
                  Expanded(child: SoftButton('+ Записать вручную', onPressed: _addManual)),
                ])
              : Column(children: [
                  _callButton(p, nextNo),
                  const SizedBox(height: 10),
                  SoftButton('+ Записать вручную', onPressed: _addManual),
                ]),
      ]),
    );

    Widget info(String label, String value, {VoidCallback? onTap}) => InkWell(
          onTap: onTap,
          child: Container(
            padding: const EdgeInsets.symmetric(vertical: 12),
            decoration: BoxDecoration(border: Border(bottom: BorderSide(color: Colors.white.withValues(alpha: .1)))),
            child: Row(children: [
              Text(label, style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 14)),
              const SizedBox(width: 12),
              Expanded(
                child: Text(value,
                    textAlign: TextAlign.right,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 14)),
              ),
            ]),
          ),
        );

    final panel = Block(
      color: p.panel,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('Сейчас вызван', style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 16)),
        const SizedBox(height: 14),
        Center(
          child: DotNumber(now == null ? '--' : (now['number'] as int).toString().padLeft(2, '0'),
              cell: 15, color: const Color(0xFF39D0AD), off: Colors.white.withValues(alpha: .08)),
        ),
        const SizedBox(height: 10),
        Text(
          now == null
              ? 'Нажми «Вызвать следующего» — номер появится здесь и в уведомлении у человека.'
              : '${now['name'] ?? 'Гость'} видит этот номер в уведомлении — покажи его на экране у стойки',
          textAlign: TextAlign.center,
          style: TextStyle(color: Colors.white.withValues(alpha: .7), fontWeight: FontWeight.w600, fontSize: 13),
        ),
        const SizedBox(height: 12),
        info('Обслужено', '${q['served'] ?? 0}'),
        info('Операторы', invite == null ? ops : '$ops · добавить',
            onTap: invite == null
                ? null
                : () async {
                    await Clipboard.setData(ClipboardData(text: invite));
                    _snack('Ссылка-приглашение скопирована — отправь её оператору');
                  }),
        info('Предупреждать за', _people(q['notify_before'] as int? ?? 2)),
        info('QR для стойки', 'скачать', onTap: () => openUrl(widget.api.qrImage(widget.code).toString())),
        const SizedBox(height: 16),
        if (open && _role == 'owner') SoftButton('Закрыть очередь', dark: true, onPressed: _close),
      ]),
    );

    return SitePage(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        TopBar(
          title: q['title'] as String,
          trailing: Pill(open ? 'открыта · ${widget.code} · ${waiting.length} в очереди' : 'закрыта · ${widget.code}',
              dot: true, color: open ? p.next : p.soft, background: p.surface),
        ),
        if (wide(context))
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(flex: 3, child: queue),
            const SizedBox(width: 16),
            Expanded(flex: 2, child: panel),
          ])
        else ...[panel, const SizedBox(height: 14), queue],
      ]),
    );
  }

  Widget _callButton(Palette p, Object? nextNo) => ArrowButton(
        nextNo == null ? 'Вызвать следующего' : 'Вызвать следующего — $nextNo',
        color: p.next,
        foreground: Colors.white,
        onPressed: nextNo == null ? null : _callNext,
      );
}

String _few(int n) => const {1: 'один человек', 2: 'двое', 3: 'трое', 4: 'четверо', 5: 'пятеро'}[n] ?? _people(n);

String _people(int n) {
  final m10 = n % 10, m100 = n % 100;
  if (m10 == 1 && m100 != 11) return '$n человек';
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return '$n человека';
  return '$n человек';
}

String _hhmm(String? iso) {
  if (iso == null) return '—';
  final t = DateTime.parse(iso).toLocal();
  return '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
}
