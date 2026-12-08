import { fireEvent, screen, waitFor, within } from '@testing-library/react-native';

import Fridge from '@/../app/(tabs)/fridge';
import RoutineScreen from '@/../app/routines/[id]';
import { addDays, seoulDateKey, seoulToIso } from '@/lib/format';
import { weekdayIndex } from '@/lib/routine';
import { syncNotifications } from '@/notifications';
import { mockApi, renderScreen } from '@/testing/render';

const mockPush = jest.fn();
const mockReplace = jest.fn();
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: mockPush, back: jest.fn(), replace: mockReplace }),
  useLocalSearchParams: () => ({ id: '4' }),
}));
jest.mock('@/notifications', () => ({
  ...jest.requireActual('@/notifications/deeplink'),
  syncNotifications: jest.fn(() => Promise.resolve()),
}));

const config = {
  name: '아침 영양제',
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
};

const agent = {
  id: 4,
  name: '아침 영양제',
  enabled: true,
  template_key: null,
  current_version_id: 30,
  current_version: 3,
  created_at: '2026-11-01T00:00:00Z',
  config,
};

const collection = {
  id: 9,
  name: '복용 기록',
  agent_id: 4,
  archived: false,
  spec: { key: 'intake', name: '복용 기록', fields: [] },
};

const today = seoulDateKey(new Date());
const at = (key: string) => seoulToIso(key, '08:10');
const record = (key: string, id: number) => ({
  id,
  collection_id: 9,
  occurred_at: at(key),
  data: { name: '아침 영양제', taken: true },
  source: 'manual',
  created_at: at(key),
  updated_at: at(key),
});

/** 어제·그제 기록(오늘은 아직). 연속 2일. */
const records = [record(addDays(today, -1), 1), record(addDays(today, -2), 2)];

function routes(extra: Record<string, unknown> = {}) {
  return {
    'GET /agents/4': agent,
    'GET /collections': [collection],
    'GET /collections/9/records': { items: records, total: 2, offset: 0, limit: 500 },
    ...extra,
  };
}

beforeEach(() => {
  mockPush.mockClear();
  mockReplace.mockClear();
  jest.mocked(syncNotifications).mockClear();
});

describe('매일 챙길 것 상세', () => {
  it('이름·"매일 아침 · N일째"·이번 주 7칸·알림 미리보기를 보여준다', async () => {
    mockApi(routes());
    await renderScreen(<RoutineScreen />);

    expect(await screen.findByRole('header', { name: '아침 영양제' })).toBeOnTheScreen();
    expect(await screen.findByText('매일 아침 · 2일째')).toBeOnTheScreen();

    const week = within(screen.getByTestId('routine-week'));
    expect(week.getByText('이번 주')).toBeOnTheScreen();
    const monday = addDays(today, -weekdayIndex(today));
    const keys = Array.from({ length: 7 }, (_, i) => addDays(monday, i));
    for (const key of keys) expect(screen.getByTestId(`week-${key}`)).toBeOnTheScreen();
    expect(screen.getByTestId(`week-${today}`)).toHaveProp(
      'accessibilityLabel',
      expect.stringContaining('오늘, 아직 안 했어요'),
    );
    const yesterday = addDays(today, -1);
    if (yesterday >= monday) {
      expect(screen.getByTestId(`week-${yesterday}`)).toHaveProp(
        'accessibilityLabel',
        expect.stringContaining('했어요'),
      );
    }
    const tomorrow = addDays(today, 1);
    if (keys.includes(tomorrow)) {
      expect(screen.getByTestId(`week-${tomorrow}`)).toHaveProp(
        'accessibilityLabel',
        expect.stringContaining('아직'),
      );
    }

    const alert = within(screen.getByTestId('routine-alert'));
    expect(alert.getByText('알림 받기')).toBeOnTheScreen();
    expect(alert.getByText('08:00')).toBeOnTheScreen();
    expect(alert.getByText('매일')).toBeOnTheScreen();
    expect(
      alert.getByText(
        '08:00에 “아침 영양제 — 챙겨 드셨나요?” 알림이 오고, “먹었어요”를 누르면 바로 기록돼요.',
      ),
    ).toBeOnTheScreen();

    await fireEvent.press(screen.getByTestId('routine-advanced'));
    expect(mockPush).toHaveBeenCalledWith('/agents/4');
  });

  it('"오늘 먹었어요"는 알림 버튼과 같은 값으로 기록을 넣는다', async () => {
    const { calls } = mockApi(
      routes({
        'POST /collections/9/records': record(today, 3),
      }),
    );
    await renderScreen(<RoutineScreen />);
    const done = await screen.findByText('오늘 먹었어요');
    await waitFor(() => expect(screen.getByTestId('routine-done')).toBeEnabled());
    await fireEvent.press(done);
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'POST')).toEqual({
        method: 'POST',
        path: '/collections/9/records',
        body: { data: { name: '아침 영양제', taken: true } },
      }),
    );
  });

  it('오늘 이미 했으면 기록 줄을 막는다', async () => {
    mockApi(
      routes({
        'GET /collections/9/records': {
          items: [record(today, 5), ...records],
          total: 3,
          offset: 0,
          limit: 500,
        },
      }),
    );
    await renderScreen(<RoutineScreen />);
    expect(await screen.findByText('오늘 기록했어요')).toBeOnTheScreen();
    expect(screen.getByTestId('routine-done')).toBeDisabled();
    expect(await screen.findByText('매일 아침 · 3일째')).toBeOnTheScreen();
  });

  it('알림 시간 변경은 수정안 → "08:00 → 07:30" 확인 → 기준 버전으로 새 버전 저장', async () => {
    const { calls } = mockApi(
      routes({
        'POST /agents/4/config/validate': { ok: true, errors: [], diff_summary: ['시각 변경'] },
        'PUT /agents/4/config': { id: 31, version: 4 },
      }),
    );
    await renderScreen(<RoutineScreen />);
    await fireEvent.press(await screen.findByLabelText('알림 시간 08:00'));
    await fireEvent.press(screen.getByLabelText('7시'));
    await fireEvent.press(screen.getByLabelText('30분'));
    await fireEvent.press(screen.getByTestId('routine-picker-next'));

    // 수정안 검사만 했고 아직 저장하지 않았다.
    const line = await screen.findByTestId('routine-review-line');
    expect(within(line).getByText('08:00 → 07:30')).toBeOnTheScreen();
    expect(screen.getByText('알림 시간 바꾸기')).toBeOnTheScreen();
    const validate = calls.find((c) => c.path === '/agents/4/config/validate');
    expect(JSON.stringify(validate?.body)).toContain('"time":"07:30"');
    expect(calls.some((c) => c.method === 'PUT')).toBe(false);

    await fireEvent.press(screen.getByTestId('routine-review-save'));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    const put = calls.find((c) => c.method === 'PUT') as {
      body: { base_version: number; config: typeof config };
    };
    expect(put.body.base_version).toBe(3);
    expect(put.body.config.steps[0]?.config.schedules[0]?.time).toBe('07:30');
    // 나머지 설정은 그대로.
    expect(put.body.config.steps[0]?.config.schedules[0]?.actions).toEqual(
      config.steps[0]?.config.schedules[0]?.actions,
    );
    await waitFor(() => expect(syncNotifications).toHaveBeenCalled());
  });

  it('수정안이 통과하지 못하면 저장하지 않고 이유를 보여준다', async () => {
    const { calls } = mockApi(
      routes({
        'POST /agents/4/config/validate': {
          ok: false,
          errors: [{ path: 'steps[0]', message: '시각이 올바르지 않습니다.' }],
          diff_summary: [],
        },
      }),
    );
    await renderScreen(<RoutineScreen />);
    await fireEvent.press(await screen.findByLabelText('알림 시간 08:00'));
    await fireEvent.press(screen.getByLabelText('9시'));
    await fireEvent.press(screen.getByTestId('routine-picker-next'));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith('/validate'))).toBe(true));
    expect(screen.queryByTestId('routine-review-line')).toBeNull();
    expect(calls.some((c) => c.method === 'PUT')).toBe(false);
  });

  it('반복에서 주말을 빼면 "매일 → 평일"을 확인한다', async () => {
    const { calls } = mockApi(
      routes({
        'POST /agents/4/config/validate': { ok: true, errors: [], diff_summary: [] },
      }),
    );
    await renderScreen(<RoutineScreen />);
    await fireEvent.press(await screen.findByTestId('routine-repeat'));
    await fireEvent.press(screen.getByLabelText('토요일 끄기'));
    await fireEvent.press(screen.getByLabelText('일요일 끄기'));
    await fireEvent.press(screen.getByTestId('routine-picker-next'));
    const line = await screen.findByTestId('routine-review-line');
    expect(within(line).getByText('매일 → 평일')).toBeOnTheScreen();
    const validate = calls.find((c) => c.path === '/agents/4/config/validate');
    expect(JSON.stringify(validate?.body)).toContain('"weekdays":["mon","tue","wed","thu","fri"]');
  });

  it('알림 받기 스위치는 반찬 켜기/끄기로 보낸다', async () => {
    const { calls } = mockApi(routes({ 'PATCH /agents/4': { ...agent, enabled: false } }));
    await renderScreen(<RoutineScreen />);
    await fireEvent(await screen.findByLabelText('알림 받기'), 'valueChange', false);
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ enabled: false }),
    );
  });

  it('루틴 규칙이 없으면 고급 화면으로 안내한다', async () => {
    mockApi(routes({ 'GET /agents/4': { ...agent, config: { ...config, steps: [] } } }));
    await renderScreen(<RoutineScreen />);
    await fireEvent.press(await screen.findByText('고급에서 보기'));
    expect(mockReplace).toHaveBeenCalledWith('/agents/4');
  });
});

describe('기록 탭', () => {
  it('매일 챙길 것 기록 줄은 루틴 상세로, 나머지 기록은 기록 화면으로 간다', async () => {
    mockApi({
      'GET /collections': [
        collection,
        { id: 11, name: '메모', agent_id: 5, archived: false, spec: { key: 'memo', fields: [] } },
      ],
      'GET /agents': [
        { ...agent, summary: '매일 08:00에 아침 영양제 알림', condition_summary: null },
        {
          id: 5,
          name: '메모',
          enabled: false,
          summary: '적으면 메모에 넣어요',
          condition_summary: '중요 항목이 참인 기록만',
        },
      ],
      'GET /agents/4': agent,
      'GET /agents/5': { ...agent, id: 5, name: '메모', config: { ...config, steps: [] } },
    });
    await renderScreen(<Fridge />);

    // 내 알림 보조 줄: 서버 문장 요약과 조건.
    expect(await screen.findByText('매일 08:00에 아침 영양제 알림')).toBeOnTheScreen();
    expect(
      screen.getByText('꺼짐 · 적으면 메모에 넣어요\n이럴 때만 · 중요 항목이 참인 기록만'),
    ).toBeOnTheScreen();

    await waitFor(async () => {
      mockPush.mockClear();
      await fireEvent.press(screen.getByTestId('record-row-9'));
      expect(mockPush).toHaveBeenCalledWith('/routines/4');
    });
    await fireEvent.press(screen.getByTestId('record-row-11'));
    expect(mockPush).toHaveBeenLastCalledWith('/collections/11');
  });
});
