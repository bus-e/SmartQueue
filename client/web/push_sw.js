// Service worker push-уведомлений: показывает уведомление и по нажатию открывает очередь.
self.addEventListener('push', (event) => {
  const data = event.data ? event.data.json() : {};
  event.waitUntil(
    self.registration.showNotification(data.title || 'SmartQueue', {
      body: data.body || '',
      data: { url: data.url || '/' },
      tag: data.url,
    }),
  );
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil(clients.openWindow(event.notification.data.url));
});
