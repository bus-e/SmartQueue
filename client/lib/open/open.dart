/// Открыть адрес в новой вкладке: на сайте — window.open, в тестах и приложении — ничего не делает.
library;

export 'open_stub.dart' if (dart.library.js_interop) 'open_web.dart';
