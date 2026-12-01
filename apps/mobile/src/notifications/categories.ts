import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Notifications from 'expo-notifications';

import { categoriesForPlan, type ActionButton } from './actions';
import type { PlanItem } from './types';

export const CATEGORY_STORAGE_KEY = 'dosirak.notificationCategories.v1';

type CategoryMap = Map<string, ActionButton[]>;

async function register(categories: CategoryMap): Promise<void> {
  await Promise.all(
    [...categories].map(([id, buttons]) =>
      Notifications.setNotificationCategoryAsync(
        id,
        buttons.map((button) => ({
          identifier: button.id,
          buttonTitle: button.label,
          // 버튼을 눌러도 앱을 앞으로 가져오지 않는다. 약 먹었어요처럼 한 번에 끝나는 동작용이다.
          options: { opensAppToForeground: false },
        })),
      ),
    ),
  );
}

/**
 * 계획에 필요한 알림 버튼 카테고리를 등록하고 저장한다.
 * iOS는 앱을 켤 때마다 카테고리를 다시 등록해야 버튼이 보여서, 저장해 두었다가
 * 오프라인으로 서버를 못 부르는 때에도 restoreCategories로 복원한다.
 * 저장본은 현재 계획의 것으로 교체한다(없어진 계획의 카테고리는 쌓이지 않는다).
 */
export async function syncCategories(plan: readonly PlanItem[]): Promise<void> {
  const categories = categoriesForPlan(plan);
  await register(categories);
  await AsyncStorage.setItem(CATEGORY_STORAGE_KEY, JSON.stringify([...categories]));
}

/** 마지막 동기화 때 저장한 카테고리를 다시 등록한다. 저장본이 없거나 깨져 있으면 아무것도 안 한다. */
export async function restoreCategories(): Promise<void> {
  const raw = await AsyncStorage.getItem(CATEGORY_STORAGE_KEY);
  if (!raw) {
    return;
  }
  let stored: unknown;
  try {
    stored = JSON.parse(raw);
  } catch {
    return;
  }
  if (!Array.isArray(stored)) {
    return;
  }
  const categories: CategoryMap = new Map();
  for (const entry of stored) {
    if (Array.isArray(entry) && typeof entry[0] === 'string' && Array.isArray(entry[1])) {
      const buttons = (entry[1] as unknown[]).filter(
        (button): button is ActionButton =>
          typeof (button as ActionButton | null)?.id === 'string' &&
          typeof (button as ActionButton | null)?.label === 'string',
      );
      if (buttons.length > 0) {
        categories.set(entry[0], buttons);
      }
    }
  }
  await register(categories);
}
