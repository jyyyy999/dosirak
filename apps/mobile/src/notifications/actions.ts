/**
 * 알림 버튼과 알림 응답 처리의 순수 로직(네이티브 모듈 없이 테스트한다).
 *
 * expo-notifications는 버튼을 알림 "카테고리"로 등록하고, 알림은 categoryIdentifier로 카테고리를
 * 고른다. 버튼 문구는 계획마다 다를 수 있어서 카테고리 id를 버튼 구성(id+문구)의 해시로 만든다.
 * 같은 구성이면 같은 카테고리를 공유하고, 문구가 바뀌면 새 카테고리가 생긴다.
 */
import { hrefFromNotificationData } from './deeplink';
import type { PlanAction, PlanItem } from './types';

export const ACTION_CATEGORY_PREFIX = 'dosirak.actions.';
/** 안드로이드가 알림 버튼을 3개까지만 보여준다(서버도 3개로 제한한다). */
export const MAX_ACTION_BUTTONS = 3;

/** 알림 버튼에 필요한 최소 정보(기록 내용은 서버가 갖고 있어서 폰에는 필요 없다). */
export interface ActionButton {
  id: string;
  label: string;
}

function toButtons(actions: readonly PlanAction[] | null | undefined): ActionButton[] {
  const seen = new Set<string>();
  const buttons: ActionButton[] = [];
  for (const action of actions ?? []) {
    const label = action.label.trim();
    if (!action.id || !label || seen.has(action.id)) {
      continue;
    }
    seen.add(action.id);
    buttons.push({ id: action.id, label });
  }
  return buttons.slice(0, MAX_ACTION_BUTTONS);
}

/** FNV-1a 32비트 해시(hex). 암호용이 아니라 카테고리 id를 짧고 일정하게 만드는 용도다. */
function fnv1a(text: string): string {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, '0');
}

/** 버튼 구성 → 카테고리 id. 버튼이 없으면 null(카테고리를 붙이지 않는다). */
export function categoryIdForActions(
  actions: readonly PlanAction[] | null | undefined,
): string | null {
  const buttons = toButtons(actions);
  if (buttons.length === 0) {
    return null;
  }
  return ACTION_CATEGORY_PREFIX + fnv1a(JSON.stringify(buttons.map((b) => [b.id, b.label])));
}

/** 계획에서 필요한 카테고리(id → 버튼 목록)를 모은다. 같은 구성은 한 번만. */
export function categoriesForPlan(plan: readonly PlanItem[]): Map<string, ActionButton[]> {
  const categories = new Map<string, ActionButton[]>();
  for (const item of plan) {
    const id = categoryIdForActions(item.actions);
    if (id !== null && !categories.has(id)) {
      categories.set(id, toButtons(item.actions));
    }
  }
  return categories;
}

/** 예약한 알림의 data에 넣는 버튼 목록(응답에서 버튼 id·문구를 알아보는 데 쓴다). */
export function buttonsForData(item: PlanItem): ActionButton[] {
  return toButtons(item.actions);
}

export type ResponseDecision =
  | { type: 'navigate'; href: string }
  | { type: 'action'; planId: string; actionId: string; label: string }
  | { type: 'ignore' };

export interface ResponseInput {
  /** 알림 본문을 탭했는지(expo의 DEFAULT_ACTION_IDENTIFIER). */
  isDefaultAction: boolean;
  actionIdentifier: string;
  /** 예약할 때 넣은 알림 data. */
  data: unknown;
}

function isButton(value: unknown): value is ActionButton {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as { id?: unknown }).id === 'string' &&
    typeof (value as { label?: unknown }).label === 'string'
  );
}

/**
 * 알림 응답이 무엇을 뜻하는지 정한다.
 * - 본문 탭: deeplink가 있으면 그 화면으로 이동.
 * - 버튼 탭: 이 알림이 가진 버튼 id와 일치하고 planId가 있을 때만 서버에 보낸다.
 * - 그 밖(모르는 버튼, 다른 앱의 알림, 이동할 곳 없음)은 무시한다.
 */
export function decideResponse({
  isDefaultAction,
  actionIdentifier,
  data,
}: ResponseInput): ResponseDecision {
  if (isDefaultAction) {
    const href = hrefFromNotificationData(data);
    return href ? { type: 'navigate', href } : { type: 'ignore' };
  }
  if (typeof data !== 'object' || data === null) {
    return { type: 'ignore' };
  }
  const { planId, actions } = data as { planId?: unknown; actions?: unknown };
  if (typeof planId !== 'string' || !Array.isArray(actions)) {
    return { type: 'ignore' };
  }
  const button = actions.filter(isButton).find((candidate) => candidate.id === actionIdentifier);
  return button
    ? { type: 'action', planId, actionId: button.id, label: button.label }
    : { type: 'ignore' };
}
