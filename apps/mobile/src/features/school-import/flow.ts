/**
 * 읽기 결과에 따라 화면이 다음에 어디로 갈지 정한다(순수 함수).
 *
 * - 자동 읽기(페이지 도착 때 앱이 알아서 읽음)는 조용히 실패한다: 로그인 전이거나 목록을 못 찾으면
 *   웹뷰에 그대로 남아 사용자가 로그인할 수 있게 한다. 실패 화면으로 웹뷰를 가리지 않는다.
 * - 사용자가 "일정 읽기"를 눌렀을 때만 실패 화면을 보여준다. 이유 코드를 같이 남겨 원인을 찾기 쉽게 한다.
 */
import type { ImportItem, ListMessage } from './types';

export type FailReason =
  'no-script' | 'not-ready' | 'timeout' | 'empty' | 'list-not-found' | 'exception' | 'unknown';

export type ReadOutcome =
  | { kind: 'preview'; items: ImportItem[]; skipped: number }
  | { kind: 'browsing'; hint: string | null }
  | { kind: 'failed'; reason: FailReason; debug?: string };

export const AUTO_MISS_HINT =
  '일정 목록을 아직 못 찾았어요. 로그인한 뒤 "일정 읽기"를 눌러 주세요.';

function reasonOf(message: ListMessage): FailReason {
  if (message.type === 'not-ready') return 'not-ready';
  if (message.type === 'result') return 'empty';
  const known: FailReason[] = ['list-not-found', 'exception'];
  return (known as string[]).includes(message.reason) ? (message.reason as FailReason) : 'unknown';
}

export function outcomeOf(message: ListMessage, auto: boolean): ReadOutcome {
  if (message.type === 'result' && message.items.length > 0) {
    return { kind: 'preview', items: message.items, skipped: message.skipped };
  }
  // 로그인 전은 자동이든 수동이든 실패가 아니다. 로그인하면 다시 읽는다.
  if (message.type === 'not-ready') {
    return { kind: 'browsing', hint: auto ? null : '먼저 학교 화면에서 로그인해 주세요.' };
  }
  if (auto) return { kind: 'browsing', hint: AUTO_MISS_HINT };
  const debug = message.type === 'result' ? message.debug : undefined;
  return debug
    ? { kind: 'failed', reason: reasonOf(message), debug }
    : { kind: 'failed', reason: reasonOf(message) };
}

/** 시간 안에 답이 없을 때 */
export function timeoutOutcome(auto: boolean): ReadOutcome {
  return auto ? { kind: 'browsing', hint: AUTO_MISS_HINT } : { kind: 'failed', reason: 'timeout' };
}
