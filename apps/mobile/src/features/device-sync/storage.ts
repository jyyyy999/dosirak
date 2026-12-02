/** 기록 ID ↔ 기기 항목 ID 연결 저장(AsyncStorage). 폰에만 있는 상태다. */
import AsyncStorage from '@react-native-async-storage/async-storage';

import type { DeviceLink, DeviceSyncState } from './types';

export const DEVICE_SYNC_STORAGE_KEY = 'dosirak.deviceSync.v1';

export const emptyState = (): DeviceSyncState => ({ version: 1, calendars: {}, links: {} });

function isLink(value: unknown): value is DeviceLink {
  if (typeof value !== 'object' || value === null) {
    return false;
  }
  const link = value as Partial<DeviceLink>;
  return (
    (typeof link.deviceId === 'string' || link.deviceId === null) &&
    typeof link.hash === 'string' &&
    (typeof link.done === 'boolean' || link.done === null)
  );
}

/** 저장본을 읽는다. 없거나 깨졌으면 빈 상태(다음 동기화에서 다시 만든다). */
export function parseState(raw: string | null): DeviceSyncState {
  if (!raw) {
    return emptyState();
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return emptyState();
  }
  if (
    typeof parsed !== 'object' ||
    parsed === null ||
    (parsed as { version?: unknown }).version !== 1
  ) {
    return emptyState();
  }
  const value = parsed as Partial<DeviceSyncState>;
  const state = emptyState();
  const calendars = value.calendars ?? {};
  if (typeof calendars.calendar === 'string') {
    state.calendars.calendar = calendars.calendar;
  }
  if (typeof calendars.reminders === 'string') {
    state.calendars.reminders = calendars.reminders;
  }
  for (const [key, links] of Object.entries(value.links ?? {})) {
    if (typeof links !== 'object' || links === null) {
      continue;
    }
    const clean: Record<string, DeviceLink> = {};
    for (const [recordId, link] of Object.entries(links as Record<string, unknown>)) {
      if (isLink(link)) {
        clean[recordId] = link;
      }
    }
    state.links[key] = clean;
  }
  return state;
}

export async function loadState(): Promise<DeviceSyncState> {
  return parseState(await AsyncStorage.getItem(DEVICE_SYNC_STORAGE_KEY));
}

export async function saveState(state: DeviceSyncState): Promise<void> {
  await AsyncStorage.setItem(DEVICE_SYNC_STORAGE_KEY, JSON.stringify(state));
}
