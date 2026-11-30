import { ANDROID_SCHEDULE_LIMIT, diffPlan, IOS_SCHEDULE_LIMIT } from '../diff';
import type { PlanItem, ScheduledEntry } from '../types';

const NOW = new Date('2026-11-30T00:00:00Z');

function item(id: string, minutesFromNow: number, kind: PlanItem['kind'] = 'class'): PlanItem {
  return {
    plan_id: id,
    fire_at: new Date(NOW.getTime() + minutesFromNow * 60_000).toISOString(),
    title: id,
    body: '',
    deeplink: null,
    kind,
  };
}

const managed = (id: string): ScheduledEntry => ({ id, managed: true });
const foreign = (id: string): ScheduledEntry => ({ id, managed: false });

describe('diffPlan', () => {
  it('폰에 아무것도 없으면 계획 전체를 가까운 순으로 추가한다', () => {
    const diff = diffPlan({
      plan: [item('b', 20), item('a', 10), item('c', 30)],
      scheduled: [],
      now: NOW,
      limit: 64,
    });
    expect(diff.toAdd.map((i) => i.plan_id)).toEqual(['a', 'b', 'c']);
    expect(diff.toCancel).toEqual([]);
  });

  it('plan_id가 같은 예약은 건드리지 않는다', () => {
    const diff = diffPlan({
      plan: [item('a', 10), item('b', 20)],
      scheduled: [managed('a'), managed('b')],
      now: NOW,
      limit: 64,
    });
    expect(diff).toEqual({ toAdd: [], toCancel: [] });
  });

  it('계획에서 사라진 예약은 취소하고 새 항목만 추가한다', () => {
    const diff = diffPlan({
      plan: [item('a', 10), item('c', 30)],
      scheduled: [managed('a'), managed('b')],
      now: NOW,
      limit: 64,
    });
    expect(diff.toAdd.map((i) => i.plan_id)).toEqual(['c']);
    expect(diff.toCancel).toEqual(['b']);
  });

  it('내용이 바뀌어 plan_id가 달라지면 옛 것을 취소하고 새 것을 추가한다', () => {
    const diff = diffPlan({
      plan: [item('class-new', 10)],
      scheduled: [managed('class-old')],
      now: NOW,
      limit: 64,
    });
    expect(diff.toAdd.map((i) => i.plan_id)).toEqual(['class-new']);
    expect(diff.toCancel).toEqual(['class-old']);
  });

  it('이미 지난 시각의 항목은 예약하지 않는다', () => {
    const diff = diffPlan({
      plan: [item('past', -5), item('now', 0), item('future', 5)],
      scheduled: [],
      now: NOW,
      limit: 64,
    });
    expect(diff.toAdd.map((i) => i.plan_id)).toEqual(['future']);
  });

  it('지난 항목이 예약으로 남아 있으면 취소 대상이다', () => {
    const diff = diffPlan({
      plan: [item('past', -5)],
      scheduled: [managed('past')],
      now: NOW,
      limit: 64,
    });
    expect(diff).toEqual({ toAdd: [], toCancel: ['past'] });
  });

  it('계획이 비면 우리가 만든 예약을 모두 취소한다(완료된 과제 등)', () => {
    const diff = diffPlan({
      plan: [],
      scheduled: [managed('a'), managed('b')],
      now: NOW,
      limit: 64,
    });
    expect(diff.toCancel.sort()).toEqual(['a', 'b']);
  });

  it('우리가 만들지 않은 예약은 취소하지 않는다', () => {
    const diff = diffPlan({ plan: [], scheduled: [foreign('x')], now: NOW, limit: 64 });
    expect(diff).toEqual({ toAdd: [], toCancel: [] });
  });

  it('같은 plan_id가 중복돼 와도 한 번만 추가한다', () => {
    const diff = diffPlan({
      plan: [item('a', 10), item('a', 10)],
      scheduled: [],
      now: NOW,
      limit: 64,
    });
    expect(diff.toAdd).toHaveLength(1);
  });

  describe('개수 제한', () => {
    const many = Array.from({ length: 100 }, (_, i) =>
      item(`n${String(i).padStart(3, '0')}`, i + 1),
    );

    it('iOS 64개 제한이면 가까운 64개만 남긴다', () => {
      const shuffled = [...many].reverse();
      const diff = diffPlan({ plan: shuffled, scheduled: [], now: NOW, limit: IOS_SCHEDULE_LIMIT });
      expect(diff.toAdd).toHaveLength(64);
      expect(diff.toAdd[0]?.plan_id).toBe('n000');
      expect(diff.toAdd[63]?.plan_id).toBe('n063');
    });

    it('이미 예약된 먼 알림은 가까운 새 알림에 자리를 내주고 취소된다', () => {
      const scheduled = many.slice(0, 64).map((i) => managed(i.plan_id));
      const nearer = item('urgent', 0.5);
      const diff = diffPlan({
        plan: [nearer, ...many],
        scheduled,
        now: NOW,
        limit: IOS_SCHEDULE_LIMIT,
      });
      expect(diff.toAdd.map((i) => i.plan_id)).toEqual(['urgent']);
      expect(diff.toCancel).toEqual(['n063']);
    });

    it('다른 기능이 예약한 알림만큼 자리를 덜 쓴다', () => {
      const scheduled = [foreign('x'), foreign('y')];
      const diff = diffPlan({ plan: many, scheduled, now: NOW, limit: 5 });
      expect(diff.toAdd.map((i) => i.plan_id)).toEqual(['n000', 'n001', 'n002']);
    });

    it('제한이 이미 다른 알림으로 가득 차면 아무것도 추가하지 않는다', () => {
      const scheduled = [foreign('x'), foreign('y')];
      const diff = diffPlan({ plan: many, scheduled, now: NOW, limit: 2 });
      expect(diff.toAdd).toEqual([]);
    });

    it('안드로이드 제한은 iOS보다 넉넉하다', () => {
      expect(ANDROID_SCHEDULE_LIMIT).toBeGreaterThan(IOS_SCHEDULE_LIMIT);
    });
  });

  it('fire_at이 같으면 plan_id 순으로 안정적으로 정렬한다', () => {
    const diff = diffPlan({
      plan: [item('b', 10), item('a', 10)],
      scheduled: [],
      now: NOW,
      limit: 1,
    });
    expect(diff.toAdd.map((i) => i.plan_id)).toEqual(['a']);
  });

  it('입력 배열을 바꾸지 않는다', () => {
    const plan = Object.freeze([item('b', 20), item('a', 10)]);
    const scheduled = Object.freeze([managed('z')]);
    expect(() => diffPlan({ plan, scheduled, now: NOW, limit: 64 })).not.toThrow();
  });
});
