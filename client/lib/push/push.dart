/// Push-уведомления в браузере. На сайте — настоящая подписка, в тестах и приложении — заглушка.
library;

export 'push_stub.dart' if (dart.library.js_interop) 'push_web.dart';
