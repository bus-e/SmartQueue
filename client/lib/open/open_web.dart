import 'dart:js_interop';

@JS('open')
external void _open(JSString url, JSString target);

/// Открыть адрес в новой вкладке браузера.
void openUrl(String url) => _open(url.toJS, '_blank'.toJS);
