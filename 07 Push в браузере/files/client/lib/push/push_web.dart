import 'dart:js_interop';

// Функции из web/push.js: проверка поддержки и подписка через service worker.
@JS('smartqueuePushSupported')
external JSBoolean _supported();

@JS('smartqueuePush')
external JSPromise<JSString> _subscribe(JSString publicKey);

/// Браузер умеет push: есть service worker, PushManager и уведомления.
bool get pushSupported {
  try {
    return _supported().toDart;
  } catch (_) {
    return false;
  }
}

/// Спросить разрешение и подписаться. Возвращает подписку в JSON или null, если человек отказал.
Future<String?> subscribePush(String publicKey) async {
  try {
    return (await _subscribe(publicKey.toJS).toDart).toDart;
  } catch (_) {
    return null;
  }
}
