/**
 * 서버 기록 ↔ 기기 항목 비교(순수 로직). 실행할 작업 목록만 만들고, 기기·서버는 sync.ts가 만진다.
 *
 * 규칙
 * - 기록 ID ↔ 기기 항목 ID 연결(DeviceLink)이 있으면 새로 만들지 않는다(중복 방지).
 * - 내용 해시가 바뀐 기록만 기기 항목을 고친다.
 * - 기록이 지워졌거나(complete일 때만 판단) 시작 값이 사라지면 기기 항목도 지운다.
 * - 사용자가 기기에서 항목을 지웠으면 연결에 표시만 하고, 기록이 바뀌기 전에는 다시 만들지 않는다.
 * - done_field가 있는 미리알림을 기기에서 완료/완료 취소하면 서버 기록에 반영한다(기기 쪽이 이긴다).
 * - 새 항목은 시작이 RECENT_WINDOW_DAYS일 전 이후인 기록만 만든다(오래된 기록을 쏟아내지 않게).
 */
import { draftHash, draftStartMs, recordToDraft } from './draft';
import type { DeviceItemDraft, DeviceLink, DeviceOp, DevicePlanInput } from './types';

export const RECENT_WINDOW_DAYS = 30;
const DAY_MS = 24 * 60 * 60 * 1000;

function hashWithDone(draft: DeviceItemDraft, done: boolean | null): string {
  return draftHash({ ...draft, completed: done });
}

export function planDeviceSync({
  records,
  complete,
  mapping,
  links,
  device,
  now,
}: DevicePlanInput): DeviceOp[] {
  const ops: DeviceOp[] = [];
  const windowStart = now.getTime() - RECENT_WINDOW_DAYS * DAY_MS;
  const seen = new Set<string>();

  for (const record of records) {
    const key = String(record.id);
    if (seen.has(key)) {
      continue;
    }
    seen.add(key);
    const link: DeviceLink | undefined = links[key];
    const draft = recordToDraft(record, mapping);

    if (!draft) {
      if (link?.deviceId) {
        ops.push({ type: 'remove', recordId: record.id, deviceId: link.deviceId });
      } else if (link) {
        ops.push({ type: 'forget', recordId: record.id });
      }
      continue;
    }
    const hash = draftHash(draft);

    if (!link) {
      if (draftStartMs(draft) >= windowStart) {
        ops.push({ type: 'create', recordId: record.id, draft });
      }
      continue;
    }

    if (link.deviceId === null) {
      // 기기에서 지운 항목. 기록 내용이 바뀌었을 때만 다시 만든다.
      if (hash !== link.hash) {
        ops.push({ type: 'create', recordId: record.id, draft });
      }
      continue;
    }

    const state = device[link.deviceId];
    if (!state?.exists) {
      ops.push(
        hash === link.hash
          ? { type: 'tombstone', recordId: record.id, hash }
          : { type: 'create', recordId: record.id, draft },
      );
      continue;
    }

    if (draft.completed !== null && typeof state.completed === 'boolean') {
      const changedOnDevice = link.done !== null && state.completed !== link.done;
      if (changedOnDevice && state.completed !== draft.completed) {
        const next = { ...draft, completed: state.completed };
        ops.push({
          type: 'pushDone',
          recordId: record.id,
          deviceId: link.deviceId,
          done: state.completed,
          draft: next,
          // 완료 상태 말고도 서버 내용이 바뀌었으면 기기 항목도 고친다.
          updateDevice: hashWithDone(next, link.done) !== link.hash,
        });
        continue;
      }
      if (state.completed !== draft.completed) {
        ops.push({ type: 'update', recordId: record.id, deviceId: link.deviceId, draft });
        continue;
      }
    }

    if (hash !== link.hash) {
      ops.push({ type: 'update', recordId: record.id, deviceId: link.deviceId, draft });
    }
  }

  if (complete) {
    for (const [key, link] of Object.entries(links)) {
      if (seen.has(key)) {
        continue;
      }
      const recordId = Number(key);
      ops.push(
        link.deviceId
          ? { type: 'remove', recordId, deviceId: link.deviceId }
          : { type: 'forget', recordId },
      );
    }
  }
  return ops;
}

/** 작업이 성공했을 때의 새 연결(없으면 연결 삭제). */
export function linkAfter(op: DeviceOp, deviceId?: string): DeviceLink | null {
  switch (op.type) {
    case 'create':
      return { deviceId: deviceId ?? null, hash: draftHash(op.draft), done: op.draft.completed };
    case 'update':
      return { deviceId: op.deviceId, hash: draftHash(op.draft), done: op.draft.completed };
    case 'pushDone':
      return { deviceId: op.deviceId, hash: draftHash(op.draft), done: op.done };
    case 'tombstone':
      return { deviceId: null, hash: op.hash, done: null };
    case 'remove':
    case 'forget':
      return null;
  }
}

/** 매핑이 설정에서 빠졌을 때: 기기 항목을 모두 지우는 작업. */
export function planRemoveAll(links: Readonly<Record<string, DeviceLink>>): DeviceOp[] {
  return Object.entries(links).map(([key, link]) =>
    link.deviceId
      ? { type: 'remove', recordId: Number(key), deviceId: link.deviceId }
      : { type: 'forget', recordId: Number(key) },
  );
}
