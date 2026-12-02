import { requireOptionalNativeModule } from 'expo';
import * as Notifications from 'expo-notifications';
import { AndroidImportance } from 'expo-notifications';
import { Platform } from 'react-native';

import { getView, listCollections } from '@/features/collections/api';
import { recordView } from '@/features/collections/schema';

const SOURCE = 'dosirak-pinned';

export async function syncPinnedViews(): Promise<void> {
  if (Platform.OS !== 'android' && Platform.OS !== 'ios') return;
  const collections = await listCollections();
  const pinned = await Promise.all(
    collections.flatMap((collection) =>
      (collection.spec.views ?? [])
        .filter((v) => v.pin)
        .map(async (view) => {
          const page = await getView(collection.id, view.key);
          const lines = page.items.slice(0, 3).map((r) => recordView(collection.spec, r).title);
          return {
            id: `${SOURCE}:${collection.id}:${view.key}`,
            title: view.label,
            body: lines.join('\n') || '표시할 기록이 없습니다.',
            collectionId: collection.id,
          };
        }),
    ),
  );
  if (requireOptionalNativeModule('ExpoWidgets')) {
    // Expo Go처럼 위젯 모듈이 없는 런타임에서도 고정 알림을 사용할 수 있다.
    const { default: widget } =
      // eslint-disable-next-line @typescript-eslint/no-require-imports
      require('@/widgets/PinnedViews') as typeof import('@/widgets/PinnedViews');
    widget.updateSnapshot({
      text: pinned.map((p) => `${p.title}\n${p.body}`).join('\n\n') || '고정한 보기가 없습니다.',
    });
  }
  if (Platform.OS !== 'android' || !(await Notifications.getPermissionsAsync()).granted) return;
  const visible = (await Notifications.getPresentedNotificationsAsync())
    .map((n) => n.request)
    .filter((r) => r.content.data?.source === SOURCE);
  for (const request of visible) {
    if (!pinned.some((p) => p.id === request.identifier)) {
      await Notifications.dismissNotificationAsync(request.identifier);
    }
  }
  if (!pinned.length) return;
  await Notifications.setNotificationChannelAsync(SOURCE, {
    name: '고정 보기',
    importance: AndroidImportance.LOW,
  });
  for (const p of pinned) {
    const old = visible.find((r) => r.identifier === p.id);
    if (old?.content.title === p.title && old.content.body === p.body) continue;
    await Notifications.scheduleNotificationAsync({
      identifier: p.id,
      content: {
        title: p.title,
        body: p.body,
        sticky: true,
        autoDismiss: false,
        sound: false,
        data: { source: SOURCE, deeplink: `dosirak://collections/${p.collectionId}` },
      },
      trigger: { channelId: SOURCE },
    });
  }
}
