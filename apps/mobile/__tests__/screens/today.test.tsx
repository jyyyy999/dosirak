import { fireEvent, screen, waitFor, within } from '@testing-library/react-native';

import TodayScreen from '@/../app/(tabs)/index';
import { BriefingSettingsCard } from '@/features/today';
import { syncNotifications } from '@/notifications';
import { mockApi, renderScreen } from '@/testing/render';

const mockPush = jest.fn();
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: mockPush, back: jest.fn(), replace: jest.fn() }),
}));
jest.mock('@/notifications', () => ({
  ...jest.requireActual('@/notifications/deeplink'),
  syncNotifications: jest.fn(() => Promise.resolve()),
}));

const school = { id: 1, name: '학교' };
const health = { id: 2, name: '건강' };

const today = {
  date: '2026-12-07',
  summary: '남은 일 2개 · 다음 11:00 과제 제출',
  timeline: [
    {
      id: 'run:3:0',
      time: '2026-12-07T00:00:00Z',
      kind: 'result',
      title: '어제 지출 2만 3천원',
      subtitle: '',
      source: { lunchbox: { id: 3, name: '돈' }, agent: { id: 5, name: '가계부' } },
      actions: [],
      done: false,
      overdue: false,
    },
    {
      id: 'record:1:7',
      time: '2026-12-07T02:00:00Z',
      kind: 'follow_up',
      title: '과제 제출',
      subtitle: '',
      source: {
        lunchbox: school,
        agent: { id: 1, name: '할 일' },
        collection: { id: 1, name: '할 일' },
      },
      actions: [
        { id: 'done', label: '완료' },
        { id: 'snooze', label: '미루기' },
      ],
      done: false,
      overdue: false,
      deeplink: 'dosirak://collections/1',
    },
    {
      id: 'plan:9',
      time: '2026-12-07T03:00:00Z',
      kind: 'reminder',
      title: '물 마시기',
      subtitle: '',
      source: { lunchbox: health, agent: { id: 2, name: '물 알림' } },
      actions: [],
      done: true,
      overdue: false,
    },
  ] as const,
  anytime: [
    {
      id: 'record:1:4',
      time: null,
      kind: 'follow_up',
      title: '어제 숙제',
      subtitle: '기한 지남 · 12월 6일(일) 20:00',
      source: { lunchbox: school, agent: { id: 1, name: '할 일' } },
      actions: [{ id: 'done', label: '완료' }],
      done: false,
      overdue: true,
    },
  ],
};

beforeEach(() => {
  mockPush.mockClear();
  jest.mocked(syncNotifications).mockClear();
});

describe('오늘 탭', () => {
  it('다음 수업을 시각·진행 중·강의실·알림과 함께 보여주고, 지난 일은 회색으로 둔다', async () => {
    const course = {
      id: 'class:1:2026-12-07',
      kind: 'class',
      title: '수업4',
      subtitle: '공학관 301',
      time: '2026-12-07T06:00:00Z',
      end_time: '2026-12-07T07:30:00Z',
      source: { lunchbox: school },
      now: true,
      reminders: [
        { id: 'early', time: '2026-12-06T14:30:00Z' },
        { id: 'same-day', time: '2026-12-07T05:00:00Z' },
      ],
    };
    const past = { ...today.timeline[1], past: true };
    mockApi({ 'GET /today': { ...today, timeline: [past, course] } });
    await renderScreen(<TodayScreen />);

    const section = within(await screen.findByTestId('today-next-class'));
    expect(section.getByText('다음 수업')).toBeOnTheScreen();
    const lesson = within(screen.getByTestId(`today-item-${course.id}`));
    expect(lesson.getByText('수업4')).toBeOnTheScreen();
    expect(lesson.getByText('15:00')).toBeOnTheScreen();
    expect(lesson.getByText('진행 중')).toBeOnTheScreen();
    expect(lesson.getByText('공학관 301 · 16:30까지')).toBeOnTheScreen();
    expect(section.getByText('알림 12월 6일 (일) 23:30 · 알림 14:00')).toBeOnTheScreen();

    // 수업은 할 일 목록에 다시 나오지 않는다.
    const todo = within(screen.getByTestId('today-todo'));
    expect(todo.queryByText('수업4')).toBeNull();
    expect(screen.getByLabelText('과제 제출 완료')).toHaveProp(
      'accessibilityState',
      expect.objectContaining({ checked: false }),
    );
  });

  it('남은 수업이 없으면 다음 수업 섹션을 숨긴다', async () => {
    mockApi({ 'GET /today': today });
    await renderScreen(<TodayScreen />);
    await screen.findByTestId('today-todo');
    expect(screen.queryByTestId('today-next-class')).toBeNull();
  });

  it('큰 제목·날짜, 시간순 할 일(출처·시각), 오늘 중 항목을 한 목록으로 보여준다', async () => {
    mockApi({ 'GET /today': today });
    await renderScreen(<TodayScreen />);
    const todo = within(await screen.findByTestId('today-todo'));
    expect(screen.getByRole('header', { name: '오늘' })).toBeOnTheScreen();
    expect(screen.getByText('12월 7일 월요일')).toBeOnTheScreen();

    expect(todo.getByText('돈 · 가계부 · 09:00')).toBeOnTheScreen();
    expect(todo.getByText('학교 · 할 일 · 11:00')).toBeOnTheScreen();
    expect(todo.getByText('건강 · 물 알림 · 12:00')).toBeOnTheScreen();
    expect(todo.getByText('기한 지남 · 12월 6일(일) 20:00')).toBeOnTheScreen();
    const titles = todo
      .getAllByText(/어제 지출|과제 제출|물 마시기|어제 숙제/)
      .map((n) => n.props.children);
    expect(titles).toEqual(['어제 지출 2만 3천원', '과제 제출', '물 마시기', '어제 숙제']);

    await fireEvent.press(screen.getByText('과제 제출'));
    expect(mockPush).toHaveBeenCalledWith('/collections/1');
  });

  it('안 낸 과제는 마감 시각과 빨강 미제출을 보여준다', async () => {
    const homework = {
      id: 'assignment:3',
      kind: 'assignment',
      title: '레포트',
      subtitle: '',
      time: '2026-12-07T14:59:00Z',
      source: { lunchbox: school, agent: { id: 1, name: '과제' } },
      done: false,
    };
    mockApi({ 'GET /today': { ...today, timeline: [homework], anytime: [] } });
    await renderScreen(<TodayScreen />);
    const row = within(await screen.findByTestId('today-item-assignment:3'));
    expect(row.getByText('학교 · 과제 · 23:59 마감')).toBeOnTheScreen();
    expect(row.getByText('미제출')).toBeOnTheScreen();
  });

  it('완료·미루기를 보내고 다시 불러온 뒤 알림을 동기화한다', async () => {
    const { calls } = mockApi({
      'GET /today': today,
      'POST /today/actions': { item_id: 'record:1:7', action: 'done', status: 'done' },
    });
    await renderScreen(<TodayScreen />);
    await fireEvent.press(await screen.findByLabelText('과제 제출 완료'));
    await waitFor(() =>
      expect(calls.filter((c) => c.method === 'POST')).toEqual([
        { method: 'POST', path: '/today/actions', body: { item_id: 'record:1:7', action: 'done' } },
      ]),
    );
    await waitFor(() => expect(calls.filter((c) => c.path === '/today')).toHaveLength(2));
    expect(syncNotifications).toHaveBeenCalled();

    await fireEvent.press(screen.getByLabelText('과제 제출 미루기'));
    await waitFor(() =>
      expect(calls.filter((c) => c.method === 'POST').at(-1)?.body).toEqual({
        item_id: 'record:1:7',
        action: 'snooze',
      }),
    );
    // 완료한 반복 알림은 체크 표시만 있고 버튼이 없다.
    expect(screen.queryByLabelText(/물 마시기/)).toBeNull();
  });

  it('가계부 반찬이 있으면 오늘 쓴 돈을 보여주고 누르면 가계부로 간다', async () => {
    mockApi({
      'GET /today': today,
      'GET /agents': [{ id: 5, name: '가계부', template_key: 'ledger', enabled: true }],
      'GET /transactions': [
        { id: 1, occurred_at: '2026-12-07T03:00:00Z', amount: 12000, merchant: '식당' },
        { id: 2, occurred_at: '2026-12-06T03:00:00Z', amount: 5000, merchant: '편의점' },
      ],
    });
    await renderScreen(<TodayScreen />);
    const spent = await screen.findByTestId('today-spent');
    expect(within(spent).getByText('오늘 쓴 돈')).toBeOnTheScreen();
    expect(within(spent).getByText('12,000원')).toBeOnTheScreen();
    await fireEvent.press(spent);
    expect(mockPush).toHaveBeenCalledWith('/ledger');
  });

  it('가계부 반찬이 없으면 오늘 쓴 돈을 숨긴다', async () => {
    mockApi({ 'GET /today': today, 'GET /agents': [] });
    await renderScreen(<TodayScreen />);
    await screen.findByTestId('today-todo');
    expect(screen.queryByTestId('today-spent')).toBeNull();
  });

  it('입력 알약은 기록이 하나면 그 기록의 빠른 입력을 연다', async () => {
    mockApi({
      'GET /today': today,
      'GET /collections': [
        { id: 4, name: '보관', agent_id: 1, archived: true, spec: {} },
        { id: 5, name: '운동', agent_id: 2, archived: false, spec: {} },
      ],
    });
    await renderScreen(<TodayScreen />);
    await screen.findByTestId('today-todo');
    await waitFor(async () => {
      mockPush.mockClear();
      await fireEvent.press(screen.getByRole('button', { name: '적거나 말해 보세요' }));
      expect(mockPush).toHaveBeenCalledWith('/collections/5/new');
    });
    mockPush.mockClear();
    await fireEvent.press(screen.getByRole('button', { name: '말로 적기' }));
    expect(mockPush).toHaveBeenCalledWith('/collections/5/new');
  });

  it('비었으면 첫 실행 화면: 예시를 누르면 입력창에 채워 열고, 가져오기로 갈 수 있다', async () => {
    mockApi({
      'GET /today': { date: '2026-12-07', summary: '', timeline: [], anytime: [] },
      'GET /collections': [
        { id: 5, name: '할 일', archived: false, spec: { key: 'todo', name: '할 일', fields: [] } },
      ],
    });
    await renderScreen(<TodayScreen />);
    expect(await screen.findByText('아직 오늘 기록이 없어요')).toBeOnTheScreen();
    await waitFor(async () => {
      mockPush.mockClear();
      await fireEvent.press(screen.getByText('“내일 4시 조별 모임”'));
      expect(mockPush).toHaveBeenCalledWith(
        `/collections/5/new?text=${encodeURIComponent('내일 4시 조별 모임')}`,
      );
    });
    await fireEvent.press(screen.getByText('결제 문자'));
    expect(mockPush).toHaveBeenCalledWith('/ledger/paste');
    await fireEvent.press(screen.getByText('학교'));
    expect(mockPush).toHaveBeenCalledWith('/school-import');
  });

  it('불러오지 못하면 오류를 보여준다', async () => {
    mockApi({});
    await renderScreen(<TodayScreen />);
    expect(await screen.findByText('아직 구현되지 않았습니다.')).toBeOnTheScreen();
  });
});

describe('브리핑 설정', () => {
  it('아침·저녁 시각과 합치기를 저장한다(비우면 끔)', async () => {
    const { calls } = mockApi({
      'GET /today/settings': {
        morning_briefing: '08:00',
        evening_briefing: '21:00',
        merge_briefings: true,
      },
      'PUT /today/settings': (init: RequestInit | undefined) => [
        200,
        JSON.parse(String(init?.body)) as unknown,
      ],
    });
    await renderScreen(<BriefingSettingsCard />);
    const morning = await screen.findByLabelText('아침 알림');
    expect(morning.props.value).toBe('08:00');

    await fireEvent.changeText(morning, '25:00');
    expect(screen.getByText('시각은 08:00처럼 적어 주세요')).toBeOnTheScreen();
    expect(screen.getByTestId('briefing-save')).toBeDisabled();

    await fireEvent.changeText(morning, '7:30');
    await fireEvent.changeText(screen.getByLabelText('저녁 알림'), '');
    await fireEvent(screen.getByLabelText('반찬별 브리핑 합치기'), 'valueChange', false);
    await fireEvent.press(screen.getByTestId('briefing-save'));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({
        morning_briefing: '07:30',
        evening_briefing: null,
        merge_briefings: false,
      }),
    );
    expect(await screen.findByText('저장했어요')).toBeOnTheScreen();
    expect(syncNotifications).toHaveBeenCalled();
  });
});
