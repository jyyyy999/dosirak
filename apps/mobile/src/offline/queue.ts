/**
 * 오프라인 입력 큐. 인터넷이 없을 때 입력(직접 입력 거래, 결제 문자 실행)을 AsyncStorage에 저장했다가
 * 온라인으로 돌아오면 순서대로 보낸다. 파일(영수증·명세서)은 큐에 넣지 않는다.
 */
import AsyncStorage from '@react-native-async-storage/async-storage';
import NetInfo from '@react-native-community/netinfo';
import { useSyncExternalStore } from 'react';

import { ApiError } from '@/api/client';
import { isNetworkError } from '@/features/api';
import type { TransactionCreate } from '@/features/types';

export const QUEUE_STORAGE_KEY = 'dosirak.offlineQueue.v1';

export type QueuedOp =
  | { type: 'createTransaction'; body: TransactionCreate }
  | { type: 'runAgent'; agentId: number; input: Record<string, unknown> }
  // 알림 버튼(G2). actedAt은 버튼을 누른 시각이라 늦게 보내도 기록 시각이 맞는다.
  | { type: 'notificationAction'; planId: string; actionId: string; actedAt: string };

export type QueueItem = {
  id: string;
  createdAt: string;
  /** 사용자에게 보여줄 설명. 예: "결제 문자 2건" */
  label: string;
  op: QueuedOp;
};

export type FlushResult = { sent: number; dropped: QueueItem[]; remaining: number };

let items: QueueItem[] = [];
let loaded = false;
let flushing: Promise<FlushResult> | null = null;
const listeners = new Set<() => void>();

function emit(): void {
  listeners.forEach((l) => l());
}

async function persist(): Promise<void> {
  await AsyncStorage.setItem(QUEUE_STORAGE_KEY, JSON.stringify(items));
  emit();
}

export async function loadQueue(): Promise<QueueItem[]> {
  if (!loaded) {
    try {
      const raw = await AsyncStorage.getItem(QUEUE_STORAGE_KEY);
      items = raw ? (JSON.parse(raw) as QueueItem[]) : [];
    } catch {
      items = [];
    }
    loaded = true;
    emit();
  }
  return items;
}

export function getQueue(): QueueItem[] {
  return items;
}

/** 테스트용 초기화 */
export function resetQueueForTest(): void {
  items = [];
  loaded = false;
  flushing = null;
}

export async function enqueue(op: QueuedOp, label: string): Promise<QueueItem> {
  await loadQueue();
  const item: QueueItem = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    createdAt: new Date().toISOString(),
    label,
    op,
  };
  items = [...items, item];
  await persist();
  return item;
}

export type Executor = (op: QueuedOp) => Promise<unknown>;

/**
 * 큐를 앞에서부터 보낸다.
 * - 네트워크 오류·5xx: 거기서 멈추고 남긴다(다음 온라인 때 다시).
 * - 4xx: 다시 보내도 실패하므로 버리고 dropped로 알려준다.
 */
export function flushQueue(execute: Executor): Promise<FlushResult> {
  flushing ??= (async () => {
    await loadQueue();
    let sent = 0;
    const dropped: QueueItem[] = [];
    while (items.length > 0) {
      const [head] = items as [QueueItem, ...QueueItem[]];
      try {
        await execute(head.op);
        sent += 1;
      } catch (error) {
        if (error instanceof ApiError && error.status < 500) {
          dropped.push(head);
        } else {
          break;
        }
      }
      items = items.filter((i) => i.id !== head.id);
      await persist();
    }
    return { sent, dropped, remaining: items.length };
  })().finally(() => {
    flushing = null;
  });
  return flushing;
}

export async function isOnline(): Promise<boolean> {
  try {
    const state = await NetInfo.fetch();
    // isConnected가 null(알 수 없음)이면 일단 보내 본다.
    return state.isConnected !== false && state.isInternetReachable !== false;
  } catch {
    return true;
  }
}

export type SubmitResult<T> = { status: 'sent'; result: T } | { status: 'queued'; item: QueueItem };

/** 온라인이면 바로 보내고, 오프라인이거나 연결 실패면 큐에 넣는다. */
export async function submitOrQueue<T>(
  op: QueuedOp,
  label: string,
  execute: (op: QueuedOp) => Promise<T>,
): Promise<SubmitResult<T>> {
  if (!(await isOnline())) {
    return { status: 'queued', item: await enqueue(op, label) };
  }
  try {
    return { status: 'sent', result: await execute(op) };
  } catch (error) {
    if (isNetworkError(error)) {
      return { status: 'queued', item: await enqueue(op, label) };
    }
    throw error;
  }
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useQueuedItems(): QueueItem[] {
  return useSyncExternalStore(subscribe, getQueue, getQueue);
}
