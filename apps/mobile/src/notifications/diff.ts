import type { PlanDiff, PlanItem, ScheduledEntry } from './types';

/** iOS는 앱당 로컬 알림을 64개까지만 예약할 수 있다. 초과분은 조용히 버려진다. */
export const IOS_SCHEDULE_LIMIT = 64;
/** Android는 하드 제한이 없지만 AlarmManager 부담을 줄이려고 상한을 둔다. */
export const ANDROID_SCHEDULE_LIMIT = 200;

export interface DiffInput {
  plan: readonly PlanItem[];
  scheduled: readonly ScheduledEntry[];
  now: Date;
  /** 폰에 동시에 예약해 둘 수 있는 최대 개수. */
  limit: number;
}

/**
 * 서버 계획과 폰의 예약을 plan_id로 비교해 추가·취소 목록을 만든다(순수 함수).
 *
 * - 이미 지난 시각(fire_at <= now)은 예약하지 않는다.
 * - 개수 제한을 넘으면 fire_at이 가까운 순으로 남긴다. 다른 앱 기능이 예약한 알림(managed=false)도
 *   제한을 쓰므로 그만큼 뺀 자리만 쓴다.
 * - plan_id는 알림 내용의 해시라서, 내용이 바뀌면 옛 id는 취소되고 새 id가 추가된다.
 * - 같은 plan_id가 중복돼 와도 한 번만 예약한다.
 * - plan_id가 같아도 시각이 바뀌었으면(조용한 시간으로 미룬 알림 등) 취소하고 다시 예약한다.
 *   예약 시각을 모르는 예전 예약(fireAt 없음)은 그대로 둔다.
 */
export function diffPlan({ plan, scheduled, now, limit }: DiffInput): PlanDiff {
  const unmanaged = scheduled.filter((entry) => !entry.managed).length;
  const capacity = Math.max(0, limit - unmanaged);

  const seen = new Set<string>();
  const wanted = plan
    .filter((item) => new Date(item.fire_at).getTime() > now.getTime())
    .filter((item) => (seen.has(item.plan_id) ? false : (seen.add(item.plan_id), true)))
    .sort(
      (a, b) =>
        new Date(a.fire_at).getTime() - new Date(b.fire_at).getTime() ||
        a.plan_id.localeCompare(b.plan_id),
    )
    .slice(0, capacity);

  const wantedAt = new Map(wanted.map((item) => [item.plan_id, Date.parse(item.fire_at)]));
  const managed = scheduled.filter((entry) => entry.managed);
  const moved = new Set(
    managed
      .filter((entry) => {
        const at = wantedAt.get(entry.id);
        return at !== undefined && entry.fireAt !== undefined && entry.fireAt !== at;
      })
      .map((entry) => entry.id),
  );
  const kept = new Set(managed.map((entry) => entry.id).filter((id) => !moved.has(id)));

  return {
    toAdd: wanted.filter((item) => !kept.has(item.plan_id)),
    toCancel: managed.map((entry) => entry.id).filter((id) => !wantedAt.has(id) || moved.has(id)),
  };
}
