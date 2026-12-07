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
  it('수업 시간과 알림을 함께 표시하고 진행 중인 수업과 지난 일정을 구분한다', async () => {
    const course = {
      id: 'class:1:2026-12-07',
      kind: 'class',
      title: '수업4',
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

    const row = await screen.findByTestId(`today-item-${course.id}`);
    const lesson = within(row);
    expect(lesson.getByText('수업4')).toBeOnTheScreen();
    expect(lesson.getByText('15:00')).toBeOnTheScreen();
    expect(lesson.getByText('~16:30')).toBeOnTheScreen();
    expect(lesson.getByText('진행 중')).toBeOnTheScreen();
    expect(lesson.getByLabelText('알림 14:00')).toHaveTextContent('🔔 14:00');
    expect(lesson.getByLabelText('알림 12월 6일 (일) 23:30')).toBeOnTheScreen();
    expect(row).not.toHaveStyle({ opacity: 0.6 });
    expect(screen.getByTestId(`today-item-${past.id}`)).toHaveStyle({ opacity: 0.6 });
    expect(screen.getByLabelText('과제 제출 완료')).toHaveProp(
      'accessibilityState',
      expect.objectContaining({ checked: false }),
    );
  });

  it('날짜·요약, 시간순 타임라인, 출처, 오늘 중 그룹을 보여준다', async () => {
    mockApi({ 'GET /today': today });
    await renderScreen(<TodayScreen />);
    // 실제 오늘이 12월 7일이면 데이터 전에도 같은 제목이 보이므로, 요약이 뜰 때까지 기다린다.
    expect(await screen.findByTestId('today-summary')).toHaveTextContent(
      '남은 일 2개 · 다음 11:00 과제 제출',
    );
    expect(screen.getByText('12월 7일 월요일')).toBeOnTheScreen();
    expect(screen.getByTestId('today-summary')).toHaveTextContent(
      '남은 일 2개 · 다음 11:00 과제 제출',
    );

    const timeline = within(screen.getByTestId('today-timeline'));
    expect(timeline.getByText('09:00')).toBeOnTheScreen();
    expect(timeline.getByText('11:00')).toBeOnTheScreen();
    expect(timeline.getByText('12:00')).toBeOnTheScreen();
    expect(timeline.getByText('돈 · 가계부')).toBeOnTheScreen();
    expect(timeline.getByText('건강 · 물 알림')).toBeOnTheScreen();
    const titles = timeline
      .getAllByText(/어제 지출|과제 제출|물 마시기/)
      .map((n) => n.props.children);
    expect(titles).toEqual(['어제 지출 2만 3천원', '과제 제출', '물 마시기']);

    const anytime = within(screen.getByTestId('today-anytime'));
    expect(anytime.getByText('오늘 중')).toBeOnTheScreen();
    expect(anytime.getByText('기한 지남 · 12월 6일(일) 20:00')).toBeOnTheScreen();

    await fireEvent.press(screen.getByText('과제 제출'));
    expect(mockPush).toHaveBeenCalledWith('/collections/1');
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

  it('비었으면 반찬을 담으라고 안내한다', async () => {
    mockApi({ 'GET /today': { date: '2026-12-07', summary: '', timeline: [], anytime: [] } });
    await renderScreen(<TodayScreen />);
    expect(await screen.findByText('도시락에 반찬을 담아보세요')).toBeOnTheScreen();
    await fireEvent.press(screen.getByText('도시락 열기'));
    expect(mockPush).toHaveBeenCalledWith('/lunchboxes');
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
