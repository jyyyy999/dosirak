import { act, fireEvent, screen, waitFor, within } from '@testing-library/react-native';
import { Alert } from 'react-native';

import HomeScreen from '@/../app/(tabs)/index';
import AgentDetailScreen from '@/../app/agents/[id]/index';
import CollectionListScreen from '@/../app/collections/index';
import CollectionScreen from '@/../app/collections/[id]/index';
import NewRecordScreen from '@/../app/collections/[id]/new';
import EditRecordScreen from '@/../app/collections/[id]/records/[recordId]';
import { keys } from '@/features/queries';
import { blocks } from '@/testing/ledgerFixture';
import { mockApi, renderScreen } from '@/testing/render';

import {
  record,
  run,
  WORKOUT,
  WORKOUT_AGENT,
  WORKOUT_AGENT_CONFIG,
  WORKOUT_SPEC,
} from '../fixtures';

const mockPush = jest.fn();
const mockBack = jest.fn();
const mockReplace = jest.fn();
let mockParams: Record<string, string> = {};
// 차트 라이브러리는 그리기만 하고 끝난 뒤에도 애니메이션 타이머를 돌려서, 화면 테스트에서는 뺀다.
// 막대·라인 선택은 chart.test.ts와 아래의 chart-bar·chart-line testID로 확인한다.
jest.mock('react-native-gifted-charts', () => ({ BarChart: () => null, LineChart: () => null }));
jest.mock('expo-router', () => ({
  useRouter: () => ({
    push: mockPush,
    back: mockBack,
    replace: mockReplace,
    canGoBack: () => true,
  }),
  useLocalSearchParams: () => mockParams,
  Stack: { Screen: () => null },
}));

const NOW_ISO = new Date().toISOString();

function summaryReply(_init: RequestInit | undefined, url: string): [number, unknown] {
  const period = new URL(url).searchParams.get('period');
  const items = [
    {
      label: '이번 주 운동',
      field: 'minutes',
      agg: 'sum',
      period: 'week',
      value: 150,
      count: 3,
      unit: null,
    },
    {
      label: '오늘 기록',
      field: null,
      agg: 'count',
      period: 'day',
      value: 2,
      count: 2,
      unit: null,
    },
    {
      label: '최고 무게',
      field: 'weight',
      agg: 'max',
      period: 'week',
      value: 80,
      count: 2,
      unit: 'kg',
    },
  ]
    .filter((i) => !period || i.period === period)
    .map((i) => ({ ...i, start: NOW_ISO, end: NOW_ISO }));
  return [200, { collection_id: 7, date: '2026-12-01', period, items }];
}

const page = (items: ReturnType<typeof record>[]) => ({
  items,
  total: items.length,
  limit: 50,
  offset: 0,
});

const RECORDS = [
  record(1, NOW_ISO, { exercise: '스쿼트', weight: 60, minutes: 30, memo: '숨긴 메모' }),
  record(2, NOW_ISO, { exercise: '데드리프트', weight: 80 }),
];

const baseRoutes = {
  'GET /collections/7': WORKOUT,
  'GET /agents/3': WORKOUT_AGENT,
  'GET /collections/7/records': page(RECORDS),
  'GET /collections/7/summary': summaryReply,
};

beforeEach(() => {
  mockPush.mockClear();
  mockBack.mockClear();
  mockReplace.mockClear();
  jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
});

describe('컬렉션 화면', () => {
  beforeEach(() => {
    mockParams = { id: '7' };
  });

  it('요약 카드·차트·기록 리스트를 스키마만으로 그리고 숨긴 필드는 뺀다', async () => {
    mockApi(baseRoutes);
    await renderScreen(<CollectionScreen />);

    const card = await screen.findByTestId('summary-primary');
    expect(within(card).getByText('이번 주 운동')).toBeOnTheScreen();
    expect(await within(card).findByText('2시간 30분')).toBeOnTheScreen();
    expect(within(screen.getByTestId('summary-card')).getByText('80kg')).toBeOnTheScreen();

    expect(await screen.findByText('스쿼트')).toBeOnTheScreen();
    expect(screen.getByText('60kg · 30분')).toBeOnTheScreen();
    expect(screen.getByText('데드리프트')).toBeOnTheScreen();
    expect(screen.queryByText(/숨긴 메모/)).toBeNull();
    expect(screen.getByText(/^오늘 · /)).toBeOnTheScreen();

    // 합계는 막대, 최대는 라인
    expect(await screen.findByTestId('chart-bar')).toBeOnTheScreen();
    expect(screen.getByTestId('chart-line')).toBeOnTheScreen();
    // 텍스트 입력을 받는 에이전트라 빠른 입력이 보인다
    expect(screen.getByTestId('quick-input')).toBeOnTheScreen();
  });

  it('기간을 바꾸면 그 기간의 요약을 보여준다', async () => {
    const { calls } = mockApi(baseRoutes);
    await renderScreen(<CollectionScreen />);
    await screen.findByTestId('summary-primary');
    await fireEvent.press(screen.getByText('일간'));
    const card = screen.getByTestId('summary-card');
    expect(await within(card).findByText('오늘 기록')).toBeOnTheScreen();
    expect(await within(card).findByText('2개')).toBeOnTheScreen();
    expect(calls.some((c) => c.path === '/collections/7/summary')).toBe(true);
  });

  it('기록을 누르면 수정 화면으로, 직접 추가는 폼으로 간다', async () => {
    mockApi(baseRoutes);
    await renderScreen(<CollectionScreen />);
    await fireEvent.press(await screen.findByText('스쿼트'));
    expect(mockPush).toHaveBeenCalledWith({
      pathname: '/collections/[id]/records/[recordId]',
      params: { id: 7, recordId: 1 },
    });
    await fireEvent.press(screen.getByTestId('open-new-record'));
    expect(mockPush).toHaveBeenLastCalledWith({
      pathname: '/collections/[id]/new',
      params: { id: 7, mode: 'manual' },
    });
  });

  it('보관된 컬렉션은 입력을 숨긴다', async () => {
    mockApi({ ...baseRoutes, 'GET /collections/7': { ...WORKOUT, archived: true } });
    await renderScreen(<CollectionScreen />);
    expect(await screen.findByText('보관된 기록이에요')).toBeOnTheScreen();
    expect(screen.queryByTestId('quick-input')).toBeNull();
    expect(screen.queryByTestId('open-new-record')).toBeNull();
  });
});

describe('빠른 입력', () => {
  beforeEach(() => {
    mockParams = { id: '7' };
  });

  const candidate = {
    collection: 'workout',
    occurred_at: null,
    data: { exercise: '런지', weight: 40 },
    confidence: 0.5,
    pending_reason: '무게를 추정했어요',
  };

  async function sendQuick(text: string) {
    await fireEvent.changeText(await screen.findByTestId('quick-input'), text);
    await fireEvent.press(screen.getByTestId('quick-send'));
  }

  it('한 줄 → 실행 → 추정 표시가 있는 미리보기 → 확정하면 저장한다', async () => {
    const { calls } = mockApi({
      ...baseRoutes,
      'POST /agents/3/run': run({ saved_record_ids: [], records: [candidate] }),
      'POST /collections/7/records': () => [201, record(10, NOW_ISO, candidate.data)],
    });
    await renderScreen(<CollectionScreen />);
    await sendQuick('런지 40kg 정도');

    expect(await screen.findByTestId('pending-preview')).toBeOnTheScreen();
    expect(calls.find((c) => c.path === '/agents/3/run')?.body).toEqual({
      input: { text: '런지 40kg 정도' },
    });
    expect(screen.getByText('무게를 추정했어요')).toBeOnTheScreen();
    // 신뢰도가 낮은 후보는 펼쳐서 필드별 입력과 추정 표시를 보여준다
    expect(screen.getByTestId('candidate-0-field-exercise').props.value).toBe('런지');
    expect(screen.getByTestId('candidate-0-field-weight').props.value).toBe('40');
    expect(screen.getAllByText('추정').length).toBeGreaterThanOrEqual(2);

    await fireEvent.changeText(screen.getByTestId('candidate-0-field-weight'), '45');
    await fireEvent.press(screen.getByTestId('confirm-candidates'));

    await waitFor(() => expect(screen.queryByTestId('pending-preview')).toBeNull());
    expect(
      calls.find((c) => c.method === 'POST' && c.path === '/collections/7/records')?.body,
    ).toEqual({ occurred_at: null, data: { exercise: '런지', weight: 45 } });
    expect(screen.getByText('1건 저장했어요')).toBeOnTheScreen();
  });

  it('시트에 원문을 보여주고, 오전·오후를 추정했으면 시간 알약으로 바꾼다', async () => {
    // 2026-12-08 16:00 KST
    const at = '2026-12-08T07:00:00.000Z';
    const { calls } = mockApi({
      ...baseRoutes,
      'POST /agents/3/run': run({
        saved_record_ids: [],
        records: [{ ...candidate, occurred_at: at, confidence: 0.9, pending_reason: null }],
      }),
      'POST /collections/7/records': () => [201, record(10, at, candidate.data)],
    });
    await renderScreen(<CollectionScreen />);
    await sendQuick('내일 4시 런지');

    expect(await screen.findByText('“내일 4시 런지”에서 읽었어요.')).toBeOnTheScreen();
    expect(screen.getByText('새 운동 기록')).toBeOnTheScreen();
    expect(screen.getByText('오전이었다면 시간을 눌러 바꾸세요.')).toBeOnTheScreen();
    await fireEvent.press(screen.getByLabelText('시간 오후 4:00, 눌러서 오전·오후 바꾸기'));
    expect(screen.getByText('오전 4:00')).toBeOnTheScreen();

    await fireEvent.press(screen.getByTestId('confirm-candidates'));
    await waitFor(() => expect(screen.queryByTestId('pending-preview')).toBeNull());
    expect(
      calls.find((c) => c.method === 'POST' && c.path === '/collections/7/records')?.body,
    ).toEqual({ occurred_at: '2026-12-07T19:00:00.000Z', data: candidate.data });
  });

  it('원문에 알림·반복 말이 있으면 알림 "30분 전"·반복 줄을 보여주고 눌러서 고른다', async () => {
    mockApi({
      ...baseRoutes,
      'POST /agents/3/run': run({
        saved_record_ids: [],
        records: [
          {
            ...candidate,
            confidence: 0.9,
            pending_reason: null,
            reminder_offset_min: 30,
            repeat: 'weekly',
          },
          { ...candidate, confidence: 0.9, pending_reason: null },
        ],
      }),
    });
    await renderScreen(<CollectionScreen />);
    await sendQuick('매주 런지 30분 전 알려줘');

    const first = within(await screen.findByTestId('candidate-0'));
    expect(within(first.getByTestId('candidate-0-offset')).getByText('30분 전')).toBeOnTheScreen();
    expect(within(first.getByTestId('candidate-0-repeat')).getByText('매주')).toBeOnTheScreen();
    // 값이 없는 후보에는 줄이 없다.
    expect(screen.queryByTestId('candidate-1-offset')).toBeNull();
    expect(screen.queryByTestId('candidate-1-repeat')).toBeNull();

    await fireEvent.press(first.getByTestId('candidate-0-offset'));
    await fireEvent.press(screen.getByLabelText('알림 1시간 전 고르기'));
    expect(within(first.getByTestId('candidate-0-offset')).getByText('1시간 전')).toBeOnTheScreen();
    expect(screen.queryByLabelText('알림 10분 전 고르기')).toBeNull();

    await fireEvent.press(first.getByTestId('candidate-0-repeat'));
    await fireEvent.press(screen.getByLabelText('반복 안 함 고르기'));
    expect(within(first.getByTestId('candidate-0-repeat')).getByText('안 함')).toBeOnTheScreen();
  });

  it('서버 검증 오류는 후보의 필드 아래에 보여주고 미리보기를 남긴다', async () => {
    mockApi({
      ...baseRoutes,
      'POST /agents/3/run': run({
        saved_record_ids: [5],
        records: [{ ...candidate, confidence: 0.9, pending_reason: null }],
      }),
      'POST /collections/7/records': () => [
        422,
        {
          detail: {
            message: '기록 값이 올바르지 않습니다.',
            errors: { weight: '숫자여야 합니다.' },
          },
        },
      ],
    });
    await renderScreen(<CollectionScreen />);
    await sendQuick('런지');
    expect(await screen.findByText('1건 저장했어요')).toBeOnTheScreen(); // 자동 저장분
    // 신뢰도가 높으면 접힌 채 값만 보여준다
    expect(screen.getByTestId('candidate-0-value-weight')).toHaveTextContent('40kg');
    await fireEvent.press(screen.getByTestId('confirm-candidates'));
    expect(await screen.findByTestId('candidate-0-error-weight')).toHaveTextContent(
      '숫자여야 합니다.',
    );
    expect(screen.getByTestId('pending-preview')).toBeOnTheScreen();
  });

  it('AI를 쓸 수 없으면 안내한다', async () => {
    mockApi({ ...baseRoutes, 'POST /agents/3/run': run({}, 'skipped_llm') });
    await renderScreen(<CollectionScreen />);
    await sendQuick('런지');
    expect(await screen.findByText('기록하지 못했어요')).toBeOnTheScreen();
  });

  it('텍스트 입력을 안 받는 에이전트면 빠른 입력이 없다', async () => {
    mockApi({
      ...baseRoutes,
      'GET /agents/3': {
        ...WORKOUT_AGENT,
        config: {
          ...WORKOUT_AGENT_CONFIG,
          triggers: [{ type: 'manual_input', accepts: ['sms_text'] }],
        },
      },
    });
    await renderScreen(<CollectionScreen />);
    await screen.findByText('스쿼트');
    expect(screen.queryByTestId('quick-input')).toBeNull();
  });
});

describe('직접 추가 폼', () => {
  beforeEach(() => {
    mockParams = { id: '7', mode: 'manual' };
  });

  it('필드 type별 입력을 자동으로 만들고, 화면 검증과 서버 검증 오류를 필드 아래에 보여준다', async () => {
    let attempt = 0;
    const { calls } = mockApi({
      ...baseRoutes,
      'POST /collections/7/records': () => {
        attempt += 1;
        return attempt === 1
          ? [422, { detail: { message: 'x', errors: { reps: '정수여야 합니다.' } } }]
          : [201, record(11, NOW_ISO, { exercise: '벤치' })];
      },
    });
    await renderScreen(<NewRecordScreen />);

    // 숨긴 필드 빼고 모든 type의 입력이 생긴다
    expect(await screen.findByTestId('field-exercise')).toBeOnTheScreen();
    expect(screen.getByTestId('field-minutes-hours')).toBeOnTheScreen();
    expect(screen.getByTestId('field-part')).toBeOnTheScreen();
    expect(screen.getByTestId('field-done')).toBeOnTheScreen();
    expect(screen.queryByTestId('field-memo')).toBeNull();

    // 필수 비움 + 숫자 오류는 보내기 전에 막는다
    await fireEvent.changeText(screen.getByTestId('field-weight'), 'abc');
    await fireEvent.press(screen.getByTestId('record-submit'));
    expect(screen.getByTestId('error-exercise')).toHaveTextContent('종목을(를) 입력해 주세요');
    expect(screen.getByTestId('error-weight')).toHaveTextContent('숫자로 입력해 주세요');
    expect(calls.some((c) => c.method === 'POST')).toBe(false);

    await fireEvent.changeText(screen.getByTestId('field-exercise'), '벤치');
    await fireEvent.changeText(screen.getByTestId('field-weight'), '50');
    await fireEvent.changeText(screen.getByTestId('field-reps'), '8');
    await fireEvent.changeText(screen.getByTestId('field-minutes-minutes'), '20');
    await fireEvent.press(screen.getByText('상체'));
    await fireEvent.press(screen.getByTestId('record-submit'));

    expect(await screen.findByTestId('error-reps')).toHaveTextContent('정수여야 합니다.');
    const body = calls.find((c) => c.method === 'POST')?.body as {
      data: Record<string, unknown>;
      occurred_at: string;
    };
    expect(body.data).toEqual({ exercise: '벤치', weight: 50, reps: 8, minutes: 20, part: '상체' });
    expect(body.occurred_at).toMatch(/\+09:00$/);

    await fireEvent.press(screen.getByTestId('record-submit'));
    await waitFor(() => expect(mockBack).toHaveBeenCalled());
  });

  it('텍스트 입력 에이전트면 말로 입력/직접 입력을 고를 수 있다(딥링크 기본은 말로 입력)', async () => {
    mockParams = { id: '7' };
    mockApi(baseRoutes);
    await renderScreen(<NewRecordScreen />);
    expect(await screen.findByTestId('quick-input')).toBeOnTheScreen();
    await fireEvent.press(screen.getByText('직접 입력'));
    expect(screen.getByTestId('field-exercise')).toBeOnTheScreen();
  });
});

describe('기록 수정', () => {
  beforeEach(() => {
    mockParams = { id: '7', recordId: '1' };
  });

  it('저장된 값을 채우고 바뀐 필드만 보낸다', async () => {
    const { calls } = mockApi({
      ...baseRoutes,
      'GET /collections/7/records/1': RECORDS[0],
      'PATCH /collections/7/records/1': () => [200, RECORDS[0]],
    });
    await renderScreen(<EditRecordScreen />);
    const weight = await screen.findByTestId('field-weight');
    expect(weight.props.value).toBe('60');
    expect(screen.getByTestId('field-minutes-minutes').props.value).toBe('30');
    await fireEvent.changeText(weight, '65');
    await fireEvent.press(screen.getByTestId('record-submit'));
    await waitFor(() => expect(mockBack).toHaveBeenCalled());
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ data: { weight: 65 } });
  });

  it('삭제를 확인하면 지운다', async () => {
    const { calls } = mockApi({
      ...baseRoutes,
      'GET /collections/7/records/1': RECORDS[0],
      'DELETE /collections/7/records/1': () => [204, null],
    });
    (Alert.alert as jest.Mock).mockImplementation(
      (_t, _m, buttons?: { text: string; onPress?: () => void }[]) =>
        buttons?.find((b) => b.text === '삭제')?.onPress?.(),
    );
    await renderScreen(<EditRecordScreen />);
    await fireEvent.press(await screen.findByTestId('delete-record'));
    await waitFor(() => expect(mockBack).toHaveBeenCalled());
    expect(calls.some((c) => c.method === 'DELETE')).toBe(true);
  });
});

describe('에이전트 상세의 컬렉션 필드 카드', () => {
  beforeEach(() => {
    mockParams = { id: '3' };
  });

  it('필드 목록을 보여주고, 말로 바꾸기로 새 버전이 되면 바로 반영한다', async () => {
    const { calls } = mockApi({
      'GET /agents/3': WORKOUT_AGENT,
      'GET /blocks': blocks,
      'GET /agents/3/runs': [],
      'GET /agents/3/versions': [],
      'GET /collections': [WORKOUT],
    });
    const { client } = await renderScreen(<AgentDetailScreen />);

    const card = await screen.findByTestId('collection-fields-card');
    expect(within(card).getByText('종목')).toBeOnTheScreen();
    expect(within(card).getByText('텍스트 · 필수')).toBeOnTheScreen();
    expect(within(card).queryByText('메모(옛 필드)')).toBeNull();
    await fireEvent.press(await within(card).findByText('기록 보기 ›'));
    expect(mockPush).toHaveBeenCalledWith('/collections/7');
    expect(calls.find((c) => c.path === '/collections')).toBeTruthy();

    // 편집 확정(useConfirmEdit)은 에이전트 상세를 다시 불러온다. 새 설정에 필드 "세트"가 생겼다.
    const before = calls.filter((c) => c.path === '/collections').length;
    const newSpec = {
      ...WORKOUT_SPEC,
      fields: [
        ...WORKOUT_SPEC.fields,
        { key: 'sets', label: '세트', type: 'integer' as const, required: false, hidden: false },
      ],
    };
    await act(async () => {
      client.setQueryData(keys.agent(3), {
        ...WORKOUT_AGENT,
        current_version_id: 31,
        current_version: 2,
        config: { ...WORKOUT_AGENT_CONFIG, collections: [newSpec] },
      });
    });
    expect(await screen.findByText('세트')).toBeOnTheScreen();
    // 저장된 스키마·요약 캐시도 다시 불러온다
    await waitFor(() =>
      expect(calls.filter((c) => c.path === '/collections').length).toBeGreaterThan(before),
    );
  });

  it('컬렉션이 없는 에이전트는 카드를 그리지 않는다', async () => {
    mockApi({
      'GET /agents/3': { ...WORKOUT_AGENT, config: { ...WORKOUT_AGENT_CONFIG, collections: [] } },
      'GET /blocks': blocks,
      'GET /agents/3/runs': [],
      'GET /agents/3/versions': [],
      'GET /collections': [],
    });
    await renderScreen(<AgentDetailScreen />);
    await screen.findByTestId('open-edit');
    expect(screen.queryByTestId('collection-fields-card')).toBeNull();
  });
});

describe('내 기록', () => {
  const SLEEP = {
    ...WORKOUT,
    id: 8,
    key: 'sleep',
    name: '수면',
    spec: {
      key: 'sleep',
      name: '수면',
      fields: [
        {
          key: 'hours',
          label: '수면 시간',
          type: 'number' as const,
          required: true,
          hidden: false,
        },
      ],
      display: { primary_field: 'hours', summaries: [] },
    },
  };

  it('홈에 컬렉션별 오늘·이번 주 요약 한 줄을 보여준다', async () => {
    mockApi({
      'GET /collections': [WORKOUT, SLEEP],
      'GET /collections/7/summary': summaryReply,
      'GET /collections/8/records': { items: [], total: 3, limit: 1, offset: 0 },
    });
    await renderScreen(<HomeScreen />);
    const section = await screen.findByTestId('home-my-records');
    expect(
      await within(section).findByText('오늘 기록 2개 · 이번 주 운동 2시간 30분'),
    ).toBeOnTheScreen();
    // 요약이 없는 컬렉션은 오늘 기록 수
    expect(await within(section).findByText('오늘 3건 기록')).toBeOnTheScreen();
    await fireEvent.press(within(section).getByText('수면'));
    expect(mockPush).toHaveBeenCalledWith('/collections/8');
  });

  it('컬렉션이 없거나 불러오지 못하면 섹션을 그리지 않는다', async () => {
    mockApi({});
    await renderScreen(<HomeScreen />);
    await screen.findByText('아직 구현되지 않았습니다.');
    expect(screen.queryByTestId('home-my-records')).toBeNull();
  });

  it('컬렉션 목록 화면', async () => {
    mockApi({ 'GET /collections': [SLEEP], 'GET /collections/8/records': page([]) });
    await renderScreen(<CollectionListScreen />);
    expect(await screen.findByText('수면')).toBeOnTheScreen();
    expect(await screen.findByText('오늘은 아직 기록이 없어요')).toBeOnTheScreen();
  });
});
