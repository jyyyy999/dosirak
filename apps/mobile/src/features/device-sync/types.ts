/**
 * 기기 내보내기(B1b) 타입.
 *
 * 매핑은 서버 에이전트 설정의 outputs에 `{block: "device_export", config: DeviceExportMapping}`로
 * 저장된다(backend/app/blocks/device/device_export.py). 서버 OpenAPI에서는 config가 임의 dict라
 * 여기서 모양을 정의한다. 필드 이름은 서버 DeviceExportConfig와 같다.
 */
import type { CollectionSpec, RecordOut } from '@/features/collections/types';

export const DEVICE_EXPORT_BLOCK = 'device_export';

export type DeviceTarget = 'calendar' | 'reminders';

export type DeviceExportMapping = {
  collection: string;
  target: DeviceTarget;
  title_field: string;
  start_field: string;
  end_field?: string | null;
  done_field?: string | null;
  notes_field?: string | null;
};

/** 매핑에서 필드를 고르는 칸. */
export type MappingRole =
  'title_field' | 'start_field' | 'end_field' | 'done_field' | 'notes_field';

/** 동기화할 매핑 하나: 에이전트 설정의 매핑 + 서버 컬렉션. */
export interface ResolvedMapping {
  agentId: number;
  agentName: string;
  collectionId: number;
  collectionName: string;
  spec: CollectionSpec;
  mapping: DeviceExportMapping;
}

/** 기기에 만들 항목(일정 또는 미리알림)의 내용. 날짜는 ISO 문자열이라 해시가 안정적이다. */
export interface DeviceItemDraft {
  target: DeviceTarget;
  title: string;
  /** 일정 시작 / 미리알림 마감. */
  start: string;
  /** 일정 끝(미리알림은 null). */
  end: string | null;
  allDay: boolean;
  notes: string | null;
  url: string;
  /** done_field가 있는 미리알림만 값이 있다. 없으면 기기의 완료 상태를 건드리지 않는다. */
  completed: boolean | null;
}

/** 기록 ID ↔ 기기 항목 ID 연결. 폰에만 저장한다. */
export interface DeviceLink {
  /** null이면 사용자가 기기에서 지운 항목(기록이 바뀌기 전에는 다시 만들지 않는다). */
  deviceId: string | null;
  /** 마지막으로 기기에 쓴 내용의 해시. */
  hash: string;
  /** 마지막으로 맞춘 완료 상태(done_field가 있는 미리알림만). */
  done: boolean | null;
}

/** recordId(문자열) → 연결. */
export type LinkMap = Record<string, DeviceLink>;

export interface DeviceSyncState {
  version: 1;
  /** 'dosirak' 전용 캘린더 id. 바뀌면(사용자가 캘린더를 지움) 그 종류의 연결을 모두 버린다. */
  calendars: { calendar?: string; reminders?: string };
  /** mappingKey(`${collectionId}:${target}`) → 연결. */
  links: Record<string, LinkMap>;
}

/** 기기에서 읽은 항목 상태. */
export interface DeviceItemState {
  exists: boolean;
  completed?: boolean;
}

export type DeviceOp =
  | { type: 'create'; recordId: number; draft: DeviceItemDraft }
  | { type: 'update'; recordId: number; deviceId: string; draft: DeviceItemDraft }
  | { type: 'remove'; recordId: number; deviceId: string }
  /** 기기에서 지운 항목: 연결은 남기고 deviceId만 비운다. */
  | { type: 'tombstone'; recordId: number; hash: string }
  /** 연결만 지운다(기기 항목은 이미 없음). */
  | { type: 'forget'; recordId: number }
  /**
   * 기기에서 완료/완료 취소한 미리알림 → 서버 기록의 done_field에 반영.
   * updateDevice면 서버 쪽 다른 내용도 바뀌어서 기기 항목도 고친다.
   */
  | {
      type: 'pushDone';
      recordId: number;
      deviceId: string;
      done: boolean;
      draft: DeviceItemDraft;
      updateDevice: boolean;
    };

export interface DevicePlanInput {
  records: readonly RecordOut[];
  /** 서버 기록을 모두 받았는지. false면 "기록이 지워짐"을 판단하지 않는다. */
  complete: boolean;
  mapping: ResolvedMapping;
  links: LinkMap;
  device: Readonly<Record<string, DeviceItemState>>;
  now: Date;
}
