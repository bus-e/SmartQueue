// Подписка на push-уведомления сайта SmartQueue (вызывается из lib/push/push_web.dart).
window.smartqueuePushSupported = () =>
  'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;

function keyBytes(base64) {
  const pad = '='.repeat((4 - (base64.length % 4)) % 4);
  const raw = atob((base64 + pad).replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

window.smartqueuePush = async (publicKey) => {
  if ((await Notification.requestPermission()) !== 'granted') throw new Error('нет разрешения');
  // отдельная область, чтобы не мешать service worker самого Flutter
  const reg = await navigator.serviceWorker.register('push_sw.js', { scope: './push/' });
  const worker = reg.installing || reg.waiting;
  if (!reg.active && worker) {
    await new Promise((ok) => worker.addEventListener('statechange', () => worker.state === 'activated' && ok()));
  }
  const sub =
    (await reg.pushManager.getSubscription()) ||
    (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(publicKey) }));
  return JSON.stringify(sub);
};
