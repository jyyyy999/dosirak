import type { AgentConfig } from '@/features/types';

import {
  changeLine,
  doneLabel,
  findRoutine,
  partOfDay,
  recordDays,
  repeatLabel,
  reminderPreview,
  routineSubtitle,
  streakDays,
  toggleWeekday,
  weekCells,
  withRoutineChange,
} from '../routine';

const SUPPLEMENT = {
  name: '복용 알림',
  triggers: [],
  steps: [
    {
      block: 'recurring_reminder',
      config: {
        schedules: [
          {
            time: '08:00',
            title: '아침 영양제',
            body: '챙겨 드셨나요?',
            actions: [
              {
                id: 'taken',
                label: '먹었어요',
                record: { collection: 'intake', data: { name: '아침 영양제', taken: true } },
              },
            ],
          },
        ],
        days_ahead: 7,
      },
    },
  ],
  outputs: [],
  collections: [],
} as unknown as AgentConfig;

describe('findRoutine', () => {
  it('기록 버튼이 있는 시각 규칙을 찾는다', () => {
    const routine = findRoutine(SUPPLEMENT);
    expect(routine).toMatchObject({
      stepIndex: 0,
      scheduleIndex: 0,
      time: '08:00',
      weekdays: null,
      title: '아침 영양제',
      action: { id: 'taken', collection: 'intake' },
      otherSchedules: 0,
    });
  });

  it('기록 버튼이 없으면 루틴이 아니다', () => {
    const plain = JSON.parse(JSON.stringify(SUPPLEMENT)) as AgentConfig;
    (plain.steps![0]!.config!.schedules as { actions: unknown[] }[])[0]!.actions = [];
    expect(findRoutine(plain)).toBeNull();
    expect(findRoutine(null)).toBeNull();
  });
});

describe('withRoutineChange', () => {
  it('시각만 바꾼 새 설정을 만들고 원본은 그대로 둔다', () => {
    const routine = findRoutine(SUPPLEMENT)!;
    const next = withRoutineChange(SUPPLEMENT, routine, { time: '07:30' });
    expect(findRoutine(next)?.time).toBe('07:30');
    expect(findRoutine(SUPPLEMENT)?.time).toBe('08:00');
    expect(findRoutine(next)?.action.label).toBe('먹었어요');
  });

  it('요일: 7개나 null이면 매일(weekdays 없음), 그 밖에는 월요일부터 정렬', () => {
    const routine = findRoutine(SUPPLEMENT)!;
    const weekdays = withRoutineChange(SUPPLEMENT, routine, { weekdays: ['fri', 'mon'] });
    expect(findRoutine(weekdays)?.weekdays).toEqual(['mon', 'fri']);
    const daily = withRoutineChange(weekdays, findRoutine(weekdays)!, { weekdays: null });
    expect(findRoutine(daily)?.weekdays).toBeNull();
  });
});

describe('streakDays', () => {
  const today = '2026-12-09'; // 수요일

  it('오늘부터 거꾸로 이어진 날을 센다', () => {
    expect(streakDays(['2026-12-09', '2026-12-08', '2026-12-07', '2026-12-05'], today)).toBe(3);
  });

  it('오늘 아직 안 했으면 어제부터 센다', () => {
    expect(streakDays(['2026-12-08', '2026-12-07'], today)).toBe(2);
  });

  it('어제도 안 했으면 0', () => {
    expect(streakDays(['2026-12-07'], today)).toBe(0);
    expect(streakDays([], today)).toBe(0);
  });

  it('챙기지 않는 요일은 건너뛴다', () => {
    // 평일만: 월(12-07) 화(12-08) 수(12-09)와 지난주 금(12-04)
    const days = ['2026-12-09', '2026-12-08', '2026-12-07', '2026-12-04'];
    expect(streakDays(days, today, ['mon', 'tue', 'wed', 'thu', 'fri'])).toBe(4);
  });
});

describe('weekCells', () => {
  it('이번 주 월~일: 한 날·놓친 날·오늘·미래', () => {
    const cells = weekCells(['2026-12-07'], '2026-12-09');
    expect(cells.map((c) => `${c.label}:${c.state}`)).toEqual([
      '월:done',
      '화:missed',
      '수:today',
      '목:future',
      '금:future',
      '토:future',
      '일:future',
    ]);
  });

  it('챙기지 않는 지난 요일은 off', () => {
    const cells = weekCells([], '2026-12-13', ['mon']);
    expect(cells[0]?.state).toBe('missed');
    expect(cells[1]?.state).toBe('off');
  });
});

describe('labels', () => {
  const routine = findRoutine(SUPPLEMENT)!;

  it('보조 줄', () => {
    expect(routineSubtitle(routine, 12)).toBe('매일 아침 · 12일째');
    expect(routineSubtitle(routine, 0)).toBe('매일 아침');
    expect(partOfDay('13:00')).toBe('낮');
    expect(partOfDay('21:30')).toBe('저녁');
    expect(partOfDay('23:00')).toBe('밤');
  });

  it('반복', () => {
    expect(repeatLabel(null)).toBe('매일');
    expect(repeatLabel(['mon', 'tue', 'wed', 'thu', 'fri'])).toBe('평일');
    expect(repeatLabel(['sat', 'sun'])).toBe('주말');
    expect(repeatLabel(['fri', 'mon'])).toBe('월·금');
  });

  it('완료 줄·미리보기·바뀌는 값', () => {
    expect(doneLabel(routine.action)).toBe('오늘 먹었어요');
    expect(doneLabel({ ...routine.action, label: '완료' })).toBe('오늘 했어요');
    expect(reminderPreview(routine)).toBe(
      '08:00에 “아침 영양제 — 챙겨 드셨나요?” 알림이 오고, “먹었어요”를 누르면 바로 기록돼요.',
    );
    expect(changeLine('08:00', '07:30')).toBe('08:00 → 07:30');
  });
});

describe('recordDays · toggleWeekday', () => {
  it('Asia/Seoul 날짜로 묶어 중복 없이 정렬한다', () => {
    expect(
      recordDays([
        { occurred_at: '2026-12-06T23:30:00Z' }, // 12월 7일 08:30
        { occurred_at: '2026-12-07T01:00:00Z' },
        { occurred_at: '2026-12-05T14:00:00Z' }, // 12월 5일 23:00
      ]),
    ).toEqual(['2026-12-05', '2026-12-07']);
  });

  it('매일(null)에서 하나를 끄면 나머지 여섯 개', () => {
    expect(toggleWeekday(null, 'sun')).toEqual(['mon', 'tue', 'wed', 'thu', 'fri', 'sat']);
    expect(toggleWeekday(['fri', 'mon'], 'wed')).toEqual(['mon', 'wed', 'fri']);
    expect(toggleWeekday(['mon'], 'mon')).toEqual([]);
  });
});
