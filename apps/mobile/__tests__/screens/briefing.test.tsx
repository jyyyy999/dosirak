import { fireEvent, screen, waitFor, within } from '@testing-library/react-native';

import BriefingScreen from '@/../app/briefing';
import TodayScreen from '@/../app/(tabs)/index';
import {
  briefingSubtitle,
  checkActionOf,
  durationText,
  hasSections,
  leaveLine,
} from '@/features/today';
import { mockApi, renderScreen } from '@/testing/render';

const mockPush = jest.fn();
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: mockPush, back: jest.fn(), replace: jest.fn() }),
}));
jest.mock('@/notifications', () => ({
  ...jest.requireActual('@/notifications/deeplink'),
  syncNotifications: jest.fn(() => Promise.resolve()),
}));

const EMPTY = {
  first_event: null,
  due_today: [],
  checklist: [],
  yesterday: null,
  evening_question: null,
};

const sections = {
  first_event: {
    id: 'class:1:2026-12-07',
    time: '2026-12-07T01:00:00Z',
    end_time: '2026-12-07T02:15:00Z',
    now: false,
    title: '자료구조',
    subtitle: '공학관 301',
    leave_at: '2026-12-07T00:00:00Z',
    commute_min: 60,
    deeplink: 'dosirak://timetable',
  },
  due_today: [
    {
      id: 'assignment:3',
      title: '레포트',
      subtitle: '자료구조',
      time: '2026-12-07T14:59:00Z',
      deeplink: 'dosirak://timetable/assignment?id=3',
    },
  ],
  checklist: [
    {
      id: 'plan:9',
      title: '비타민',
      subtitle: '건강 · 매일 챙길 것',
      done: false,
      actions: [
        { id: 'take', label: '먹었어요' },
        { id: 'snooze', label: '미루기' },
      ],
      deeplink: null,
    },
    {
      id: 'record:1:4',
      title: '빨래',
      subtitle: '',
      done: true,
      actions: [{ id: 'undo', label: '완료 취소' }],
      deeplink: null,
    },
  ],
  yesterday: {
    spent_krw: 23000,
    spent_count: 3,
    workout: { collection_id: 7, name: '운동', count: 2, text: '스쿼트 외 1개' },
  },
  evening_question: {
    item_id: 'plan:12',
    text: '오늘 운동했어요?',
    time: '2026-12-07T12:00:00Z',
    options: [
      { id: 'yes', label: '했어요' },
      { id: 'no', label: '쉬었어요' },
    ],
    deeplink: null,
  },
};

const briefing = (s: object) => ({
  slot: 'morning',
  title: '좋은 아침이에요',
  body: '오늘 할 일 3개',
  date: '2026-12-07',
  sections: s,
});

beforeEach(() => mockPush.mockClear());

describe('아침 브리핑 화면', () => {
  it('큰 제목과 다섯 섹션을 보여준다', async () => {
    mockApi({ 'GET /today/briefing': briefing(sections) });
    await renderScreen(<BriefingScreen />);

    await screen.findByTestId('briefing-first');
    expect(screen.getByRole('header', { name: '오늘의 도시락' })).toBeOnTheScreen();
    expect(screen.getByText(/^12월 7일 월요일 · \d\d:\d\d$/)).toBeOnTheScreen();

    const first = within(screen.getByTestId('briefing-first'));
    expect(first.getByText('첫 일정')).toBeOnTheScreen();
    expect(first.getByText('자료구조')).toBeOnTheScreen();
    expect(first.getByText('10:00')).toBeOnTheScreen();
    expect(first.getByText('공학관 301 · 11:15까지')).toBeOnTheScreen();
    expect(first.getByText('통학 1시간이면 09:00엔 나가요')).toBeOnTheScreen();

    const due = within(screen.getByTestId('briefing-due'));
    expect(due.getByText('오늘 마감')).toBeOnTheScreen();
    expect(due.getByText('레포트')).toBeOnTheScreen();
    expect(due.getByText('23:59')).toBeOnTheScreen();

    const checks = within(screen.getByTestId('briefing-checklist'));
    expect(checks.getByText('챙길 것')).toBeOnTheScreen();
    expect(screen.getByLabelText('비타민 완료')).toHaveProp(
      'accessibilityState',
      expect.objectContaining({ checked: false }),
    );
    expect(screen.getByLabelText('빨래 완료 취소')).toHaveProp(
      'accessibilityState',
      expect.objectContaining({ checked: true }),
    );

    const yesterday = within(screen.getByTestId('briefing-yesterday'));
    expect(yesterday.getByText('23,000원')).toBeOnTheScreen();
    expect(yesterday.getByText('스쿼트 외 1개')).toBeOnTheScreen();
    await fireEvent.press(screen.getByTestId('briefing-spent'));
    expect(mockPush).toHaveBeenCalledWith('/ledger');
    await fireEvent.press(screen.getByTestId('briefing-workout'));
    expect(mockPush).toHaveBeenCalledWith('/collections/7');

    const question = within(screen.getByTestId('briefing-question'));
    expect(question.getByText('저녁에 물어볼게요')).toBeOnTheScreen();
    expect(question.getByText('오늘 운동했어요?')).toBeOnTheScreen();
    expect(question.getByText('했어요')).toBeOnTheScreen();
    expect(question.getByText('쉬었어요')).toBeOnTheScreen();
  });

  it('비어 있는 섹션은 숨긴다', async () => {
    mockApi({
      'GET /today/briefing': briefing({ ...EMPTY, due_today: sections.due_today }),
    });
    await renderScreen(<BriefingScreen />);
    expect(await screen.findByTestId('briefing-due')).toBeOnTheScreen();
    for (const id of ['first', 'checklist', 'yesterday', 'question']) {
      expect(screen.queryByTestId(`briefing-${id}`)).toBeNull();
    }
  });

  it('통학 시간이 없으면 나갈 시각 줄을 숨긴다', async () => {
    const first = { ...sections.first_event, leave_at: null, commute_min: null };
    mockApi({ 'GET /today/briefing': briefing({ ...EMPTY, first_event: first }) });
    await renderScreen(<BriefingScreen />);
    expect(await screen.findByTestId('briefing-first')).toBeOnTheScreen();
    expect(screen.queryByText(/통학/)).toBeNull();
  });

  it('모두 비었으면 안내만 보여준다', async () => {
    mockApi({ 'GET /today/briefing': briefing(EMPTY) });
    await renderScreen(<BriefingScreen />);
    expect(await screen.findByText(/오늘은 챙길 것이 없어요/)).toBeOnTheScreen();
  });

  it('챙길 것 체크와 저녁 질문 답은 기존 오늘 동작으로 보낸다', async () => {
    const { calls } = mockApi({
      'GET /today/briefing': briefing(sections),
      'POST /today/actions': { item_id: 'plan:9', action: 'take', status: 'done' },
    });
    await renderScreen(<BriefingScreen />);
    await fireEvent.press(await screen.findByLabelText('비타민 완료'));
    await waitFor(() =>
      expect(calls.filter((c) => c.method === 'POST').at(-1)?.body).toEqual({
        item_id: 'plan:9',
        action: 'take',
      }),
    );
    // 완료 뒤 브리핑을 다시 불러온다.
    await waitFor(() =>
      expect(calls.filter((c) => c.path === '/today/briefing').length).toBeGreaterThan(1),
    );

    await fireEvent.press(screen.getByLabelText('오늘 운동했어요? 쉬었어요'));
    await waitFor(() =>
      expect(calls.filter((c) => c.method === 'POST').at(-1)?.body).toEqual({
        item_id: 'plan:12',
        action: 'no',
      }),
    );
  });
});

describe('오늘 탭 진입', () => {
  it('맨 위 "오늘의 도시락" 줄을 누르면 브리핑으로 간다', async () => {
    mockApi({
      'GET /today': {
        date: '2026-12-07',
        summary: '',
        timeline: [],
        anytime: [
          {
            id: 'record:1:4',
            time: null,
            kind: 'follow_up',
            title: '빨래',
            subtitle: '',
            source: { lunchbox: { id: 1, name: '집' } },
            actions: [{ id: 'done', label: '완료' }],
            done: false,
            overdue: false,
          },
        ],
      },
    });
    await renderScreen(<TodayScreen />);
    await fireEvent.press(await screen.findByTestId('today-briefing'));
    expect(mockPush).toHaveBeenCalledWith('/briefing');
  });
});

describe('브리핑 표시 규칙', () => {
  it('durationText', () => {
    expect(durationText(40)).toBe('40분');
    expect(durationText(60)).toBe('1시간');
    expect(durationText(90)).toBe('1시간 30분');
  });

  it('leaveLine: 통학 시간과 나갈 시각이 모두 있을 때만', () => {
    expect(leaveLine(sections.first_event)).toBe('통학 1시간이면 09:00엔 나가요');
    expect(leaveLine({ ...sections.first_event, leave_at: null })).toBeNull();
    expect(leaveLine(null)).toBeNull();
  });

  it('briefingSubtitle', () => {
    expect(briefingSubtitle('2026-12-07', new Date('2026-12-06T23:12:00Z'))).toBe(
      '12월 7일 월요일 · 08:12',
    );
  });

  it('checkActionOf: 했으면 완료 취소, 아니면 미루기가 아닌 첫 동작', () => {
    expect(checkActionOf(sections.checklist[0]!)).toBe('take');
    expect(checkActionOf(sections.checklist[1]!)).toBe('undo');
    expect(checkActionOf({ ...sections.checklist[1]!, actions: [] })).toBeNull();
  });

  it('hasSections', () => {
    expect(hasSections(undefined)).toBe(false);
    expect(hasSections(EMPTY)).toBe(false);
    expect(hasSections({ ...EMPTY, checklist: sections.checklist })).toBe(true);
  });
});
