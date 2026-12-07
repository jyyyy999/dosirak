import { act, fireEvent, screen, waitFor } from '@testing-library/react-native';
import type { ReactNode } from 'react';
import { Alert } from 'react-native';

import SchoolImportScreen from '@/../app/school-import/[id]';
import { mockApi, renderScreen } from '@/testing/render';

const MAIN = 'https://lms.suwings.syu.ac.kr/ilos/main/main_form.acl';
const LOGIN = 'https://lms.suwings.syu.ac.kr/ilos/main/member/login_form.acl';

const mockNavigate = jest.fn();
const mockPush = jest.fn();
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: mockPush, navigate: mockNavigate, back: jest.fn() }),
  useLocalSearchParams: () => ({ id: 'syu-eclass' }),
  Stack: { Screen: () => null },
}));
jest.mock('@/notifications', () => ({ syncNotifications: jest.fn(() => Promise.resolve()) }));

type WebProps = {
  onLoadEnd: (e: { nativeEvent: { url: string } }) => void;
  onMessage: (e: { nativeEvent: { data: string; url: string } }) => void;
  children?: ReactNode;
};
const mockWeb: { props?: WebProps; injected: string[] } = { injected: [] };

jest.mock('react-native-webview', () => {
  /* eslint-disable @typescript-eslint/no-require-imports -- 목업 팩토리 안에서는 require만 쓸 수 있다. */
  const { forwardRef, useImperativeHandle } = require('react') as typeof import('react');
  const { View } = require('react-native') as typeof import('react-native');
  /* eslint-enable @typescript-eslint/no-require-imports */
  const MockWebView = forwardRef<unknown, WebProps>((props, ref) => {
    mockWeb.props = props;
    useImperativeHandle(ref, () => ({
      injectJavaScript: (code: string) => mockWeb.injected.push(code),
      clearCache: jest.fn(),
    }));
    return <View testID="mock-webview" />;
  });
  MockWebView.displayName = 'MockWebView';
  return { WebView: MockWebView };
});

const inDays = (d: number, hour = '23:59') => {
  const date = new Date(Date.now() + d * 86400000 + 9 * 3600000).toISOString().slice(0, 10);
  return `${date}T${hour}:00+09:00`;
};

const loaded = (url: string) => act(() => mockWeb.props!.onLoadEnd({ nativeEvent: { url } }));
const message = (data: unknown, url = MAIN) =>
  act(() => mockWeb.props!.onMessage({ nativeEvent: { data: JSON.stringify(data), url } }));

beforeEach(() => {
  mockWeb.injected = [];
  jest.clearAllMocks();
});

describe('학교에서 과제 가져오기', () => {
  it('메인에 도착하면 읽고, 고른 과제만 넣는다', async () => {
    const alert = jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    const { calls } = mockApi({
      'POST /assignments/import': { created: [{ id: 1 }], skipped: 1 },
    });
    await renderScreen(<SchoolImportScreen />);
    expect(screen.getByText(/비밀번호를 보지 않아요/)).toBeOnTheScreen();

    // 로그인 화면에서는 읽지 않는다.
    await loaded(LOGIN);
    expect(mockWeb.injected).toHaveLength(0);
    expect(screen.getByTestId('school-url')).toHaveTextContent(/login_form\.acl/);

    await loaded(MAIN);
    expect(mockWeb.injected).toHaveLength(1);
    expect(mockWeb.injected[0]).toContain('schedule_view_list_form');

    await message({
      type: 'result',
      pages: 2,
      skipped: 1,
      items: [
        {
          title: '가상 발표자료',
          courseName: '가상경영론',
          section: '901-01',
          dueAt: inDays(2),
          allDay: false,
          status: '미제출',
          kind: 'assignment',
        },
        {
          title: '연습 문제',
          courseName: '가짜통계학',
          dueAt: inDays(3, '09:00'),
          allDay: false,
          kind: 'assignment',
        },
        { title: '기말고사', dueAt: inDays(5, '00:00'), allDay: true, kind: 'academic' },
      ],
    });

    expect(screen.getByText('가상경영론(901-01)', { exact: false })).toBeOnTheScreen();
    expect(screen.getByText('미제출')).toBeOnTheScreen();
    expect(screen.getByText(/읽지 못한 일정 1개/)).toBeOnTheScreen();
    // 학사 일정은 처음에 해제
    expect(screen.getByLabelText('기말고사 넣기')).not.toBeChecked();
    expect(screen.getByLabelText('가상 발표자료 넣기')).toBeChecked();

    await fireEvent.press(screen.getByLabelText('연습 문제 넣기'));
    await fireEvent.press(screen.getByText('1개 넣기'));

    await waitFor(() => expect(alert).toHaveBeenCalled());
    expect(calls).toContainEqual({
      method: 'POST',
      path: '/assignments/import',
      body: {
        items: [
          {
            title: '가상 발표자료',
            course_name: '가상경영론',
            section: '901-01',
            due_at: inDays(2),
            done: false,
            source: 'syu-eclass',
          },
        ],
      },
    });
    expect(alert).toHaveBeenCalledWith(
      '과제를 가져왔어요',
      '1개를 넣었어요. 이미 있는 1개는 건너뛰었어요',
    );
    expect(mockNavigate).toHaveBeenCalledWith('/timetable');
  });

  it('로그인 전이면 기다렸다가 다시 메인에 오면 읽는다', async () => {
    mockApi({});
    await renderScreen(<SchoolImportScreen />);
    await loaded(MAIN);
    await message({ type: 'not-ready' });
    expect(screen.getByText('로그인하면 일정 목록을 자동으로 읽어요')).toBeOnTheScreen();
    await loaded(MAIN);
    expect(mockWeb.injected).toHaveLength(2);
  });

  it.each([
    ['읽기 실패', { type: 'error', reason: 'list-not-found' }],
    ['0개', { type: 'result', items: [], skipped: 0, pages: 2 }],
  ])(
    '자동 읽기가 %s면 웹뷰에 남고, "일정 읽기"로 다시 실패하면 대체 안내를 보여 준다',
    async (_, data) => {
      mockApi({});
      await renderScreen(<SchoolImportScreen />);
      await loaded(MAIN);
      await message(data);
      // 자동 읽기 실패는 웹뷰를 가리지 않는다(로그인할 수 있어야 한다).
      expect(screen.queryByTestId('import-failed')).toBeNull();
      expect(screen.getByTestId('mock-webview')).toBeOnTheScreen();
      expect(screen.getByText(/일정 목록을 아직 못 찾았어요/)).toBeOnTheScreen();

      await fireEvent.press(screen.getByTestId('read-now'));
      expect(mockWeb.injected).toHaveLength(2);
      await message(data);
      expect(screen.getByTestId('import-failed')).toHaveTextContent(
        /화면을 못 읽었어요\. 일정 목록을 스크린샷으로 넣어주세요/,
      );
      expect(screen.getByTestId('import-fail-reason')).toHaveTextContent(
        data.type === 'error' ? /list-not-found/ : /empty/,
      );

      await fireEvent.press(screen.getByTestId('back-to-school'));
      expect(screen.queryByTestId('import-failed')).toBeNull();
      expect(screen.getByText('일정 읽기')).toBeOnTheScreen();
    },
  );

  it('일정 화면이 아닐 때 "일정 읽기"를 누르면 첫 화면을 다시 불러 도착하면 읽는다', async () => {
    mockApi({});
    await renderScreen(<SchoolImportScreen />);
    await loaded(LOGIN);
    await fireEvent.press(screen.getByTestId('read-now'));
    expect(mockWeb.injected).toHaveLength(1);
    expect(mockWeb.injected[0]).toContain('main_form.acl');
    await loaded(MAIN);
    expect(mockWeb.injected).toHaveLength(2);
    await message({ type: 'error', reason: 'exception' });
    // 수동 읽기였으므로 실패 화면을 보여 준다.
    expect(screen.getByTestId('import-fail-reason')).toHaveTextContent(/exception/);
  });

  it('실패 화면에서 과제 직접 추가로 갈 수 있다', async () => {
    mockApi({});
    await renderScreen(<SchoolImportScreen />);
    await loaded(MAIN);
    await message({ type: 'not-ready' });
    await fireEvent.press(screen.getByTestId('read-now'));
    await message({ type: 'error', reason: 'list-not-found' });
    await fireEvent.press(screen.getByText('과제 직접 추가'));
    expect(mockPush).toHaveBeenCalledWith('/timetable/assignment');
  });

  it('읽는 중이 아니거나 일정 화면이 아닌 곳에서 온 메시지는 무시한다', async () => {
    mockApi({});
    await renderScreen(<SchoolImportScreen />);
    await message({ type: 'error', reason: 'exception' });
    expect(screen.queryByTestId('import-failed')).toBeNull();
    await loaded(MAIN);
    await message({ type: 'error', reason: 'exception' }, 'https://evil.example.com/');
    expect(screen.queryByTestId('import-failed')).toBeNull();
    expect(screen.getByText('일정 목록을 읽는 중…')).toBeOnTheScreen();
  });
});

describe('과제 상세 읽기', () => {
  const DETAIL = 'https://lms.suwings.syu.ac.kr/ilos/st/course/report_view_form.acl';
  const ROOM = 'https://lms.suwings.syu.ac.kr/ilos/st/course/submain_form.acl';
  const listItems = () => [
    {
      title: '가상 보고서',
      courseName: '가상경영론',
      dueAt: inDays(2),
      allDay: false,
      status: '미제출',
      kind: 'assignment',
      page: 0,
      linkIndex: 0,
    },
    {
      title: '가짜 퀴즈',
      courseName: '가짜통계학',
      dueAt: inDays(3),
      allDay: false,
      kind: 'assignment',
      page: 0,
      linkIndex: 1,
    },
    // 다음 달 목록의 과제는 목록 정보만
    {
      title: '다음 달 과제',
      dueAt: inDays(30),
      allDay: false,
      kind: 'assignment',
      page: 1,
      linkIndex: 0,
    },
    { title: '종강', dueAt: inDays(5, '00:00'), allDay: true, kind: 'academic', page: 0 },
  ];
  const reportDetail = {
    kind: 'report',
    fields: [
      { label: '제목', value: '가상 보고서' },
      { label: '배점', value: '20' },
      { label: '제출방식', value: '파일 제출' },
    ],
    description: '가상 기업을 분석하세요.\n분량: A4 2쪽\n글자 크기: 10pt\n넷째 줄',
    attachments: ['가짜_양식.hwp'],
  };

  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('목록 → 상세 2개 중 하나는 시간 초과 → 미리보기에 상세 1개만', async () => {
    jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
    const { calls } = mockApi({
      'POST /assignments/import': { created: [{ id: 1 }, { id: 2 }], skipped: 0, updated: 0 },
    });
    await renderScreen(<SchoolImportScreen />);
    await loaded(MAIN);
    await message({ type: 'result', pages: 2, skipped: 0, items: listItems() });

    // 이번 달 과제 2개만 상세를 읽는다. 먼저 목록 화면으로 돌아간다.
    expect(screen.getByTestId('detail-progress')).toHaveTextContent('과제 내용 읽는 중 1/2');
    expect(mockWeb.injected.at(-1)).toContain('main_form.acl');
    await loaded(MAIN);
    expect(mockWeb.injected.at(-1)).toContain('"linkIndex":0');
    expect(mockWeb.injected.at(-1)).toContain('"title":"가상 보고서"');
    await loaded(ROOM); // 과목방을 거쳐
    await loaded(DETAIL);
    expect(mockWeb.injected.at(-1)).toContain('bbsview');
    // 다른 사이트에서 온 상세 결과는 받지 않는다.
    await message({ type: 'detail', index: 0, detail: reportDetail }, 'https://evil.example.com/');
    expect(screen.getByTestId('detail-progress')).toHaveTextContent(/1\/2$/);
    await message({ type: 'detail', index: 0, detail: reportDetail }, DETAIL);

    expect(screen.getByTestId('detail-progress')).toHaveTextContent('과제 내용 읽는 중 2/2');
    await loaded(MAIN);
    expect(mockWeb.injected.at(-1)).toContain('"linkIndex":1');
    // 둘째 과제는 20초 안에 상세 화면에 닿지 못한다.
    await act(() => jest.advanceTimersByTime(20_000));

    expect(screen.queryByTestId('detail-progress')).toBeNull();
    expect(screen.getByLabelText('가상 보고서 넣기')).toBeChecked();
    expect(screen.queryByLabelText('가짜 퀴즈 내용 보기')).toBeNull(); // 상세 없음
    expect(screen.queryByTestId('import-detail')).toBeNull();

    // 줄을 누르면 펼쳐서 배점·제출방식·설명 앞부분·첨부 이름을 보여 준다.
    await fireEvent.press(screen.getByLabelText('가상 보고서 내용 보기'));
    const shown = screen.getByTestId('import-detail');
    expect(shown).toHaveTextContent(/배점 · 20/);
    expect(shown).toHaveTextContent(/제출방식 · 파일 제출/);
    expect(shown).toHaveTextContent(/가상 기업을 분석하세요/);
    expect(shown).toHaveTextContent(/첨부 · 가짜_양식\.hwp/);
    expect(screen.getByText(/가상 기업을 분석하세요/)).toHaveProp('numberOfLines', 3);
    // 상세가 있는 줄을 눌러도 체크는 그대로다.
    expect(screen.getByLabelText('가상 보고서 넣기')).toBeChecked();

    await fireEvent.press(screen.getByText('3개 넣기'));
    await waitFor(() => expect(calls.some((c) => c.path === '/assignments/import')).toBe(true));
    const body = calls.find((c) => c.path === '/assignments/import')!.body as {
      items: Record<string, unknown>[];
    };
    expect(body.items[0]).toMatchObject({
      title: '가상 보고서',
      kind: 'report',
      description: reportDetail.description,
      fields: reportDetail.fields,
      attachments: ['가짜_양식.hwp'],
      source: 'syu-eclass',
    });
    expect(body.items[1]).not.toHaveProperty('kind');
    expect(body.items[1]).not.toHaveProperty('description');
  });

  it('"건너뛰기"를 누르면 읽은 데까지 미리보기로 간다', async () => {
    mockApi({});
    await renderScreen(<SchoolImportScreen />);
    await loaded(MAIN);
    await message({ type: 'result', pages: 2, skipped: 0, items: listItems() });
    await loaded(MAIN);
    await loaded(DETAIL);
    await message(
      { type: 'detail', index: 0, detail: { ...reportDetail, submittedAt: inDays(-1, '15:20') } },
      DETAIL,
    );
    await fireEvent.press(screen.getByTestId('skip-details'));
    expect(screen.getByText('과제 3개')).toBeOnTheScreen();
    // 제출 시각이 있으면 제출로 보고 처음 체크를 끈다.
    expect(screen.getByLabelText('가상 보고서 넣기')).not.toBeChecked();
    expect(screen.getByLabelText('가상 보고서 내용 보기')).toBeOnTheScreen();
    const injectedBefore = mockWeb.injected.length;
    jest.advanceTimersByTime(60_000);
    expect(mockWeb.injected).toHaveLength(injectedBefore); // 더 열지 않는다
  });
});
