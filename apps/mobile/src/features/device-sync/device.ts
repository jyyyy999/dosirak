/**
 * 기기 캘린더·미리알림 접근(expo-calendar). 'dosirak' 전용 캘린더에만 쓴다.
 * 다른 캘린더의 일정은 읽지도 고치지도 않는다.
 */
import * as Calendar from 'expo-calendar/legacy';
import { Platform } from 'react-native';

import { colors } from '@/components/theme';

import type { DeviceItemDraft, DeviceItemState, DeviceTarget } from './types';

export const DOSIRAK_CALENDAR_TITLE = 'dosirak';

export type DevicePermission = 'granted' | 'denied' | 'undetermined';

const toPermission = (r: { granted: boolean; canAskAgain?: boolean; status?: string }) =>
  r.granted ? 'granted' : r.status === 'undetermined' ? 'undetermined' : 'denied';

export async function getDevicePermission(target: DeviceTarget): Promise<DevicePermission> {
  if (target === 'reminders' && Platform.OS !== 'ios') {
    return 'denied';
  }
  const response =
    target === 'calendar'
      ? await Calendar.getCalendarPermissionsAsync()
      : await Calendar.getRemindersPermissionsAsync();
  return toPermission(response);
}

export async function requestDevicePermission(target: DeviceTarget): Promise<DevicePermission> {
  if (target === 'reminders' && Platform.OS !== 'ios') {
    return 'denied';
  }
  const response =
    target === 'calendar'
      ? await Calendar.requestCalendarPermissionsAsync()
      : await Calendar.requestRemindersPermissionsAsync();
  return toPermission(response);
}

const entityType = (target: DeviceTarget) =>
  target === 'calendar' ? Calendar.EntityTypes.EVENT : Calendar.EntityTypes.REMINDER;

async function createDosirakCalendar(target: DeviceTarget): Promise<string> {
  const base = {
    title: DOSIRAK_CALENDAR_TITLE,
    color: colors.primary,
    entityType: entityType(target),
    name: DOSIRAK_CALENDAR_TITLE,
  };
  if (Platform.OS === 'ios') {
    const source =
      target === 'calendar'
        ? (await Calendar.getDefaultCalendarAsync()).source
        : (await Calendar.getCalendarsAsync(Calendar.EntityTypes.REMINDER)).find(
            (c) => c.allowsModifications,
          )?.source;
    if (!source?.id) {
      throw new Error('캘린더를 만들 계정을 찾지 못했어요.');
    }
    return Calendar.createCalendarAsync({ ...base, sourceId: source.id });
  }
  return Calendar.createCalendarAsync({
    ...base,
    source: { isLocalAccount: true, name: DOSIRAK_CALENDAR_TITLE, type: 'LOCAL' },
    ownerAccount: DOSIRAK_CALENDAR_TITLE,
    accessLevel: Calendar.CalendarAccessLevel.OWNER,
  });
}

/**
 * 'dosirak' 캘린더 id. 저장된 id가 아직 있으면 그대로, 없으면 같은 이름의 쓰기 가능한 캘린더,
 * 그것도 없으면 새로 만든다.
 */
export async function ensureDosirakCalendar(
  target: DeviceTarget,
  storedId: string | undefined,
): Promise<string> {
  const calendars = await Calendar.getCalendarsAsync(entityType(target));
  if (storedId && calendars.some((c) => c.id === storedId)) {
    return storedId;
  }
  const existing = calendars.find(
    (c) => c.title === DOSIRAK_CALENDAR_TITLE && c.allowsModifications,
  );
  return existing ? existing.id : createDosirakCalendar(target);
}

/**
 * 종일 항목은 그날 0시로, 시각 항목은 그 시각으로.
 * 안드로이드 CalendarContract는 종일 일정을 UTC 0시·UTC 시간대로 받아야 해서 utc=true로 만든다.
 */
function toDate(value: string, allDay: boolean, hour = 0, utc = false): Date {
  if (allDay) {
    const [y, m, d] = value.split('-').map(Number) as [number, number, number];
    return utc ? new Date(Date.UTC(y, m - 1, d, hour)) : new Date(y, m - 1, d, hour);
  }
  return new Date(value);
}

/** 날짜만 있는 미리알림 마감은 그날 오전 9시로 둔다. */
const REMINDER_ALL_DAY_HOUR = 9;

function eventDetails(draft: DeviceItemDraft) {
  const utcAllDay = draft.allDay && Platform.OS === 'android';
  return {
    title: draft.title,
    startDate: toDate(draft.start, draft.allDay, 0, utcAllDay),
    endDate: toDate(draft.end ?? draft.start, draft.allDay, 0, utcAllDay),
    allDay: draft.allDay,
    notes: draft.notes ?? '',
    url: draft.url,
    timeZone: utcAllDay ? 'UTC' : Intl.DateTimeFormat().resolvedOptions().timeZone,
  };
}

function reminderDetails(draft: DeviceItemDraft) {
  const due = toDate(draft.start, draft.allDay, REMINDER_ALL_DAY_HOUR);
  return {
    title: draft.title,
    dueDate: due,
    startDate: due,
    notes: draft.notes ?? '',
    url: draft.url,
    alarms: [{ relativeOffset: 0 }],
    // done_field가 없으면 완료 상태를 건드리지 않는다.
    ...(draft.completed === null ? {} : { completed: draft.completed }),
  };
}

export async function createDeviceItem(
  calendarId: string,
  draft: DeviceItemDraft,
): Promise<string> {
  return draft.target === 'calendar'
    ? Calendar.createEventAsync(calendarId, eventDetails(draft))
    : Calendar.createReminderAsync(calendarId, reminderDetails(draft));
}

export async function updateDeviceItem(id: string, draft: DeviceItemDraft): Promise<void> {
  if (draft.target === 'calendar') {
    await Calendar.updateEventAsync(id, eventDetails(draft));
  } else {
    await Calendar.updateReminderAsync(id, reminderDetails(draft));
  }
}

export async function deleteDeviceItem(target: DeviceTarget, id: string): Promise<void> {
  try {
    if (target === 'calendar') {
      await Calendar.deleteEventAsync(id);
    } else {
      await Calendar.deleteReminderAsync(id);
    }
  } catch (error) {
    // 이미 지워진 항목이면 성공으로 본다.
    if (!(await readDeviceItem(target, id).then((s) => s.exists))) {
      return;
    }
    throw error;
  }
}

/** 기기 항목 하나를 읽는다. 없으면(사용자가 지움) exists=false. */
export async function readDeviceItem(target: DeviceTarget, id: string): Promise<DeviceItemState> {
  try {
    if (target === 'calendar') {
      const event = await Calendar.getEventAsync(id);
      return { exists: Boolean(event?.id) };
    }
    const reminder = await Calendar.getReminderAsync(id);
    return reminder?.id
      ? { exists: true, completed: Boolean(reminder.completed) }
      : { exists: false };
  } catch {
    return { exists: false };
  }
}
