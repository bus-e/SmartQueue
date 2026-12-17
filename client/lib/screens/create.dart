import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api.dart';
import '../queue_code.dart';
import '../session.dart';
import '../theme.dart';
import '../widgets/ui.dart';

/// Форма «Создать очередь» из макета: название, Обычная / Бизнес, «Предупреждать за − 2 +».
/// Стоит блоком на главной и отдельной страницей /create.
class CreateForm extends StatefulWidget {
  const CreateForm({super.key, required this.api, required this.onCreated});

  final ApiClient api;
  final ValueChanged<Map<String, dynamic>> onCreated;

  @override
  State<CreateForm> createState() => _CreateFormState();
}

class _CreateFormState extends State<CreateForm> {
  final _title = TextEditingController();
  final _name = TextEditingController();
  String _type = 'regular';
  int _before = 2;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    Session.load().then((t) {
      if (mounted && t != null) setState(() => widget.api.guestToken ??= t);
    });
  }

  Future<void> _create() async {
    final title = _title.text.trim();
    if (title.isEmpty) {
      setState(() => _error = 'Как назвать очередь?');
      return;
    }
    if (widget.api.guestToken == null && _name.text.trim().isEmpty) {
      setState(() => _error = 'Как тебя показать в очереди?');
      return;
    }
    setState(() => _busy = true);
    try {
      if (widget.api.guestToken == null) {
        await widget.api.guest(_name.text.trim());
        await Session.save(widget.api.guestToken!);
      }
      final q = await widget.api.createQueue(title, type: _type, notifyBefore: _before);
      setState(() => _error = null);
      widget.onCreated(q);
    } on ApiError catch (e) {
      setState(() => _error = e.message);
    } catch (_) {
      setState(() => _error = 'Нет связи с сервером');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _title.dispose();
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final field = p.field;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      LabeledField(
          label: 'Название', hint: 'Придумай название', controller: _title, fieldKey: const Key('title'), color: field),
      if (widget.api.guestToken == null) ...[
        const SizedBox(height: 10),
        LabeledField(label: 'Твоё имя в очереди', controller: _name, fieldKey: const Key('creator'), color: field),
      ],
      const SizedBox(height: 12),
      _Segments(
        value: _type,
        items: const {'regular': 'Обычная', 'business': 'Бизнес'},
        onChanged: (v) => setState(() => _type = v),
      ),
      const SizedBox(height: 10),
      Text('Обычная — управляет первый в очереди. Бизнес — вызывает оператор.',
          style: TextStyle(color: p.soft, fontSize: 13, fontWeight: FontWeight.w600)),
      const SizedBox(height: 12),
      Container(
        padding: const EdgeInsets.fromLTRB(14, 6, 6, 6),
        decoration: BoxDecoration(color: field, borderRadius: BorderRadius.circular(16)),
        child: Row(children: [
          Expanded(
            child: FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: Text('Предупреждать за',
                  maxLines: 1, style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: p.ink)),
            ),
          ),
          _Round(icon: Icons.remove, tooltip: 'Меньше', onTap: _before > 1 ? () => setState(() => _before--) : null),
          SizedBox(
            width: 34,
            child: Text('$_before',
                key: const Key('before'),
                textAlign: TextAlign.center,
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: p.ink)),
          ),
          _Round(icon: Icons.add, tooltip: 'Больше', onTap: _before < 10 ? () => setState(() => _before++) : null),
        ]),
      ),
      if (_error != null)
        Padding(
          padding: const EdgeInsets.only(top: 10),
          child: Text(_error!, style: const TextStyle(color: Colors.redAccent, fontWeight: FontWeight.w600)),
        ),
      const SizedBox(height: 14),
      ArrowButton(_busy ? 'Создаём…' : 'Создать и получить QR', onPressed: _busy ? null : _create),
    ]);
  }
}

/// Переключатель «Обычная / Бизнес»: серая дорожка, выбранное — белая плашка.
class _Segments extends StatelessWidget {
  const _Segments({required this.value, required this.items, required this.onChanged});

  final String value;
  final Map<String, String> items;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Container(
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(color: p.off, borderRadius: BorderRadius.circular(16)),
      child: Row(children: [
        for (final e in items.entries)
          Expanded(
            child: GestureDetector(
              onTap: () => onChanged(e.key),
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 150),
                height: 44,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: e.key == value ? p.surface : Colors.transparent,
                  borderRadius: BorderRadius.circular(12),
                  boxShadow: e.key == value
                      ? [
                          BoxShadow(
                              color: Colors.black.withValues(alpha: .08), blurRadius: 6, offset: const Offset(0, 2))
                        ]
                      : null,
                ),
                child: Text(e.value,
                    style:
                        TextStyle(fontWeight: FontWeight.w800, color: e.key == value ? p.ink : p.soft, fontSize: 15)),
              ),
            ),
          ),
      ]),
    );
  }
}

class _Round extends StatelessWidget {
  const _Round({required this.icon, required this.tooltip, required this.onTap});

  final IconData icon;
  final String tooltip;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Tooltip(
      message: tooltip,
      child: Material(
        color: p.surface,
        shape: const CircleBorder(),
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: onTap,
          child: SizedBox(width: 40, height: 40, child: Icon(icon, size: 18, color: onTap == null ? p.soft : p.ink)),
        ),
      ),
    );
  }
}

/// Страница /create: форма, а после создания — код и QR, чтобы распечатать и повесить у двери.
class CreateScreen extends StatefulWidget {
  const CreateScreen({super.key, required this.api, this.created});

  final ApiClient api;
  final Map<String, dynamic>? created; // уже создана на главной — сразу код и QR

  @override
  State<CreateScreen> createState() => _CreateScreenState();
}

class _CreateScreenState extends State<CreateScreen> {
  late Map<String, dynamic>? _created = widget.created;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final q = _created;
    return SitePage(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const TopBar(),
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 480),
            child: Block(
              color: p.surface,
              child: q == null
                  ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      const BlockTitle('Новая очередь'),
                      CreateForm(api: widget.api, onCreated: (q) => setState(() => _created = q)),
                    ])
                  : _done(context, q),
            ),
          ),
        ),
      ]),
    );
  }

  Widget _done(BuildContext context, Map<String, dynamic> q) {
    final p = Palette.of(context);
    final code = q['code'] as String;
    final link = widget.api.joinLink(code);
    final business = q['type'] == 'business';
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      BlockTitle(q['title'] as String,
          hint: business ? 'Бизнес-очередь — ты оператор' : 'Обычная очередь — ты в начале'),
      Container(
        padding: const EdgeInsets.all(20),
        decoration: BoxDecoration(color: p.wait, borderRadius: BorderRadius.circular(22)),
        child: Column(children: [
          Text(QueueCode.pretty(code),
              key: const Key('code'),
              style: TextStyle(fontSize: 34, fontWeight: FontWeight.w800, letterSpacing: 6, color: p.ink)),
          const SizedBox(height: 12),
          ClipRRect(
            borderRadius: BorderRadius.circular(16),
            child: Image.network(
              widget.api.qrImage(code).toString(),
              width: 220,
              height: 220,
              errorBuilder: (_, __, ___) => const SizedBox(height: 40, child: Center(child: Text('QR не загрузился'))),
            ),
          ),
          const SizedBox(height: 10),
          Text('Распечатай QR и повесь у двери — по нему встают в очередь.',
              textAlign: TextAlign.center, style: TextStyle(color: p.soft, fontWeight: FontWeight.w600)),
        ]),
      ),
      const SizedBox(height: 14),
      Row(children: [
        Expanded(
          child: SoftButton('Скопировать ссылку', icon: Icons.link, onPressed: () async {
            await Clipboard.setData(ClipboardData(text: link));
            if (context.mounted) {
              ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Ссылка скопирована')));
            }
          }),
        ),
        const SizedBox(width: 10),
        Expanded(
          child: ArrowButton(business ? 'К пульту' : 'Моё место',
              onPressed: () => Navigator.pushReplacementNamed(context, '/position', arguments: code)),
        ),
      ]),
    ]);
  }
}
