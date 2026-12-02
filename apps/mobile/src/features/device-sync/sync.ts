/**
 * 기기 내보내기 동기화(서버 기록 ↔ 기기 캘린더·미리알림).
 *
 * 1. 모든 에이전트의 현재 설정에서 device_export 매핑을 모은다(서버가 원본).
 * 2. 매핑마다 컬렉션 기록을 모두 받아 diff.ts로 작업을 만들고 기기에 적용한다.
 * 3. 기기에서 완료한 미리알림은 서버 기록의 done_field를 PATCH한다. 실패하면 연결을 그대로 두어
 *    다음 동기화에서 다시 시도한다(기기에 완료 상태가 남아 있어 따로 큐에 넣지 않는다).
 * 4. 설정에서 빠진 매핑의 기기 항목은 지운다. 설정을 못 읽었으면 아무것도 지우지 않는다.
 */
import { Platform } from 'react-native';
import { useSyncExternalStore } from 'react';

import { queryClient } from '@/api/queryClient';
import { listCollections, listRecords, updateRecord } from '@/features/collections/api';
import type { Collection, RecordOut } from '@/features/collections/types';
import { getAgent, listAgents } from '@/features/api';

import {
  createDeviceItem,
  deleteDeviceItem,
  ensureDosirakCalendar,
  getDevicePermission,
  readDeviceItem,
  updateDeviceItem,
} from './device';
import { linkAfter, planDeviceSync, planRemoveAll } from './diff';
import { mappingKey, mappingsFromConfig, validateMapping, type DevicePlatform } from './mapping';
import { loadState, saveState } from './storage';
import type {
  DeviceItemState,
  DeviceOp,
  DeviceSyncState,
  DeviceTarget,
  LinkMap,
  ResolvedMapping,
} from './types';

const PAGE_SIZE = 500;
/** 컬렉션 하나에서 읽을 최대 기록 수. 넘으면 "지워진 기록" 판단을 하지 않는다. */
const MAX_RECORDS = 3000;

export interface MappingStatus {
  key: string;
  agentId: number;
  agentName: string;
  collectionId: number;
  collectionKey: string;
  collectionName: string;
  target: DeviceTarget;
  /** 매핑 오류·권한 문제 등. 있으면 이 매핑은 건너뛰었다. */
  errors: string[];
  /** 지금 기기에 있는 항목 수. */
  exported: number;
}

export type DeviceSyncResult =
  | { status: 'no-mappings'; at: string }
  | {
      status: 'synced';
      at: string;
      mappings: MappingStatus[];
      created: number;
      updated: number;
      removed: number;
      doneUpdates: number;
      failed: number;
    };

/** 서버 설정 → 동기화할 매핑. 검증에 실패한 매핑은 errors와 함께 돌려준다. */
export async function resolveMappings(
  platform: DevicePlatform,
): Promise<{ resolved: ResolvedMapping[]; invalid: MappingStatus[] }> {
  const agents = await listAgents();
  const details = await Promise.all(agents.map((a) => getAgent(a.id)));
  const collections = await listCollections();
  const byAgentKey = new Map<string, Collection>(
    collections.filter((c) => !c.archived).map((c) => [`${c.agent_id}:${c.key}`, c]),
  );
  const resolved: ResolvedMapping[] = [];
  const invalid: MappingStatus[] = [];
  for (const agent of details) {
    for (const mapping of mappingsFromConfig(agent.config)) {
      const collection = byAgentKey.get(`${agent.id}:${mapping.collection}`);
      if (!collection) {
        continue; // 설정에 컬렉션이 없으면 서버 설정 검증 단계의 문제라 여기서는 건너뛴다.
      }
      const item: ResolvedMapping = {
        agentId: agent.id,
        agentName: agent.name,
        collectionId: collection.id,
        collectionName: collection.name,
        spec: collection.spec,
        mapping,
      };
      const errors = validateMapping(mapping, collection.spec, platform);
      if (errors.length > 0) {
        invalid.push(statusOf(item, errors, 0));
      } else {
        resolved.push(item);
      }
    }
  }
  return { resolved, invalid };
}

function statusOf(item: ResolvedMapping, errors: string[], exported: number): MappingStatus {
  return {
    key: mappingKey(item.collectionId, item.mapping.target),
    agentId: item.agentId,
    agentName: item.agentName,
    collectionId: item.collectionId,
    collectionKey: item.mapping.collection,
    collectionName: item.collectionName,
    target: item.mapping.target,
    errors,
    exported,
  };
}

async function fetchAllRecords(
  collectionId: number,
): Promise<{ records: RecordOut[]; complete: boolean }> {
  const records: RecordOut[] = [];
  for (let offset = 0; offset < MAX_RECORDS; offset += PAGE_SIZE) {
    const page = await listRecords(collectionId, { limit: PAGE_SIZE, offset });
    records.push(...page.items);
    if (page.items.length < PAGE_SIZE || records.length >= page.total) {
      return { records, complete: true };
    }
  }
  return { records, complete: false };
}

async function readLinked(
  target: DeviceTarget,
  links: LinkMap,
): Promise<Record<string, DeviceItemState>> {
  const ids = Object.values(links)
    .map((l) => l.deviceId)
    .filter((id): id is string => id !== null);
  const states = await Promise.all(ids.map((id) => readDeviceItem(target, id)));
  return Object.fromEntries(ids.map((id, i) => [id, states[i] ?? { exists: false }]));
}

interface ApplyCounts {
  created: number;
  updated: number;
  removed: number;
  doneUpdates: number;
  failed: number;
}

/** 작업을 하나씩 적용하고 성공한 것만 연결에 반영한다. */
async function applyOps(
  ops: readonly DeviceOp[],
  target: DeviceTarget,
  calendarId: string,
  collectionId: number,
  doneField: string | null | undefined,
  links: LinkMap,
  counts: ApplyCounts,
): Promise<void> {
  for (const op of ops) {
    try {
      let deviceId: string | undefined;
      switch (op.type) {
        case 'create':
          deviceId = await createDeviceItem(calendarId, op.draft);
          counts.created += 1;
          break;
        case 'update':
          await updateDeviceItem(op.deviceId, op.draft);
          counts.updated += 1;
          break;
        case 'remove':
          await deleteDeviceItem(target, op.deviceId);
          counts.removed += 1;
          break;
        case 'pushDone':
          if (doneField) {
            await updateRecord(collectionId, op.recordId, { data: { [doneField]: op.done } });
            counts.doneUpdates += 1;
          }
          if (op.updateDevice) {
            await updateDeviceItem(op.deviceId, op.draft);
            counts.updated += 1;
          }
          break;
        case 'tombstone':
        case 'forget':
          break;
      }
      const next = linkAfter(op, deviceId);
      if (next) {
        links[String(op.recordId)] = next;
      } else {
        delete links[String(op.recordId)];
      }
    } catch (error) {
      counts.failed += 1;
      console.warn('기기 내보내기 작업에 실패했습니다.', op.type, error);
    }
  }
}

const targetOfKey = (key: string): DeviceTarget =>
  key.endsWith(':reminders') ? 'reminders' : 'calendar';

/** 'dosirak' 캘린더를 확인한다. id가 바뀌었으면(사용자가 지움) 그 종류의 연결을 모두 버린다. */
async function calendarFor(state: DeviceSyncState, target: DeviceTarget): Promise<string> {
  const previous = state.calendars[target];
  const id = await ensureDosirakCalendar(target, previous);
  if (previous && previous !== id) {
    for (const key of Object.keys(state.links)) {
      if (targetOfKey(key) === target) {
        delete state.links[key];
      }
    }
  }
  state.calendars[target] = id;
  return id;
}

async function runDeviceSync(): Promise<DeviceSyncResult> {
  const platform = Platform.OS as DevicePlatform;
  const at = new Date().toISOString();
  const { resolved, invalid } = await resolveMappings(platform);
  const state = await loadState();
  const counts: ApplyCounts = { created: 0, updated: 0, removed: 0, doneUpdates: 0, failed: 0 };
  const statuses: MappingStatus[] = [...invalid];
  const permission: Partial<Record<DeviceTarget, boolean>> = {};
  const hasPermission = async (target: DeviceTarget) => {
    permission[target] ??= (await getDevicePermission(target)) === 'granted';
    return permission[target];
  };

  // 오류가 있는 매핑의 기기 항목은 지우지 않는다(필드 이름을 고치는 중일 수 있다).
  const keep = new Set([
    ...invalid.map((m) => m.key),
    ...resolved.map((m) => mappingKey(m.collectionId, m.mapping.target)),
  ]);

  for (const item of resolved) {
    const { target } = item.mapping;
    const key = mappingKey(item.collectionId, target);
    if (!(await hasPermission(target))) {
      statuses.push(
        statusOf(item, [`${target === 'calendar' ? '캘린더' : '미리알림'} 권한이 없어요.`], 0),
      );
      continue;
    }
    try {
      const calendarId = await calendarFor(state, target);
      const links: LinkMap = { ...(state.links[key] ?? {}) };
      const [{ records, complete }, device] = await Promise.all([
        fetchAllRecords(item.collectionId),
        readLinked(target, links),
      ]);
      const ops = planDeviceSync({
        records,
        complete,
        mapping: item,
        links,
        device,
        now: new Date(),
      });
      await applyOps(
        ops,
        target,
        calendarId,
        item.collectionId,
        item.mapping.done_field,
        links,
        counts,
      );
      state.links[key] = links;
      await saveState(state);
      const exported = Object.values(links).filter((l) => l.deviceId !== null).length;
      statuses.push(statusOf(item, [], exported));
    } catch (error) {
      counts.failed += 1;
      statuses.push(statusOf(item, [errorText(error)], 0));
    }
  }

  // 설정에서 빠진 매핑: 기기 항목을 지운다.
  for (const [key, links] of Object.entries(state.links)) {
    if (keep.has(key)) {
      continue;
    }
    const target = targetOfKey(key);
    if (Object.keys(links).length > 0 && !(await hasPermission(target))) {
      continue;
    }
    const remaining: LinkMap = { ...links };
    await applyOps(planRemoveAll(links), target, '', 0, null, remaining, counts);
    if (Object.keys(remaining).length === 0) {
      delete state.links[key];
    } else {
      state.links[key] = remaining;
    }
    await saveState(state);
  }

  if (counts.doneUpdates > 0) {
    // 기기에서 완료한 기록을 화면에도 보여 준다.
    void queryClient.invalidateQueries({ queryKey: ['collections'] });
  }
  if (resolved.length === 0 && invalid.length === 0 && counts.removed === 0) {
    return { status: 'no-mappings', at };
  }
  return { status: 'synced', at, mappings: statuses, ...counts };
}

function errorText(error: unknown): string {
  return error instanceof Error && error.message ? error.message : '동기화하지 못했어요.';
}

// --- 실행 직렬화와 상태 구독 ----------------------------------------------------

export interface DeviceSyncStatus {
  running: boolean;
  last: DeviceSyncResult | null;
  error: string | null;
}

let status: DeviceSyncStatus = { running: false, last: null, error: null };
const listeners = new Set<() => void>();

function setStatus(next: Partial<DeviceSyncStatus>): void {
  status = { ...status, ...next };
  listeners.forEach((l) => l());
}

let running: Promise<DeviceSyncResult> | null = null;
let queued: Promise<DeviceSyncResult> | null = null;

/**
 * 기기 내보내기를 동기화한다. 동시에 여러 번 불려도 하나씩만 돌고, 실행 중에 들어온 요청은
 * 끝난 뒤 한 번만 더 실행한다(알림 동기화와 같은 방식).
 */
export function syncDeviceExports(): Promise<DeviceSyncResult> {
  if (running === null) {
    setStatus({ running: true });
    running = runDeviceSync()
      .then((result) => {
        setStatus({ last: result, error: null });
        return result;
      })
      .catch((error: unknown) => {
        setStatus({ error: errorText(error) });
        throw error;
      })
      .finally(() => {
        running = null;
        setStatus({ running: queued !== null });
      });
    return running;
  }
  queued ??= running
    .catch(() => undefined)
    .then(() => {
      queued = null;
      return syncDeviceExports();
    });
  return queued;
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};
const getStatus = () => status;

export function useDeviceSyncStatus(): DeviceSyncStatus {
  return useSyncExternalStore(subscribe, getStatus, getStatus);
}

/** 테스트용 초기화 */
export function resetDeviceSyncForTest(): void {
  status = { running: false, last: null, error: null };
  running = null;
  queued = null;
}
