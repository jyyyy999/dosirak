import { blocks } from '@/testing/ledgerFixture';
import { fireEvent, screen, waitFor } from '@testing-library/react-native';

import SettingsScreen from '@/../app/(tabs)/settings';
import AssignmentsScreen from '@/../app/(tabs)/assignments';
import TimetableScreen from '@/../app/(tabs)/timetable';
import { CommentCard } from '@/components/ReportCharts';
import { seoulParts } from '@/lib/format';
import { syncNotifications } from '@/notifications';
import { mockApi, renderScreen } from '@/testing/render';

jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), back: jest.fn(), replace: jest.fn() }),
}));
jest.mock('@/notifications', () => ({
  ...jest.requireActual('@/notifications/permission'),
  syncNotifications: jest.fn(() => Promise.resolve()),
  requestNotificationPermission: jest.fn(() => Promise.resolve(false)),
}));
jest.mock('expo-notifications', () => ({
  getPermissionsAsync: jest.fn(() =>
    Promise.resolve({ granted: false, status: 'denied', canAskAgain: false }),
  ),
  requestPermissionsAsync: jest.fn(() => Promise.resolve({ granted: true, status: 'granted' })),
}));

const today = seoulParts(new Date()).weekday;
const inHours = (h: number) => new Date(Date.now() + h * 3600000).toISOString();

const course = {
  id: 1,
  name: '자료구조',
  weekday: today,
  start_time: '09:00:00',
  end_time: '10:15:00',
  room: '공학관 301',
  notify_before_min: 10,
};
const assignment = {
  id: 5,
  course_id: 1,
  title: '연결 리스트 과제',
  due_at: inHours(50),
  done: false,
};

describe('시간표', () => {
  it('주간 그리드에 수업을 그린다', async () => {
    mockApi({ 'GET /courses': [course] });
    await renderScreen(<TimetableScreen />);
    expect(await screen.findByTestId('course-1')).toBeOnTheScreen();
  });
});

describe('과제', () => {
  it('다가오는 마감에 D-n을 보여주고, 과제 완료 후 알림을 동기화한다', async () => {
    const { calls } = mockApi({
      'GET /courses': [course],
      'GET /assignments': [assignment],
      'PATCH /assignments/5': { ...assignment, done: true },
    });
    await renderScreen(<AssignmentsScreen />);
    const upcoming = await screen.findByTestId('deadline-upcoming');
    expect(upcoming).toHaveTextContent(/연결 리스트 과제/);
    expect(screen.getByText(/^D-[23]$/)).toBeOnTheScreen();

    await fireEvent.press(screen.getByLabelText('연결 리스트 과제 완료'));
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: 'PATCH',
        path: '/assignments/5',
        body: { done: true },
      }),
    );
    await waitFor(() => expect(syncNotifications).toHaveBeenCalled());
  });
});

describe('설정', () => {
  it('이번 달 LLM 비용을 블록별로, 알림 권한 상태를 보여준다', async () => {
    mockApi({
      'GET /today/settings': {
        morning_briefing: '08:00',
        evening_briefing: null,
        merge_briefings: true,
      },
      'GET /blocks': blocks,
      'GET /usage/summary': {
        month: '2026-11',
        total_cost_krw: 1234,
        total_input_tokens: 1000,
        total_output_tokens: 500,
        calls: 7,
        by_agent: [],
        by_model: [],
        by_block: [
          { key: 'categorize', cost_krw: 200, input_tokens: 1, output_tokens: 1, calls: 5 },
          { key: 'receipt_extract', cost_krw: 1034, input_tokens: 1, output_tokens: 1, calls: 2 },
        ],
      },
    });
    await renderScreen(<SettingsScreen />);
    expect(await screen.findByText('1,234원')).toBeOnTheScreen();
    expect(screen.getByText('영수증 인식')).toBeOnTheScreen();
    expect(screen.getByText('카테고리 분류')).toBeOnTheScreen();
    expect(await screen.findByText('거부됨')).toBeOnTheScreen();
  });
});

describe('리포트 AI 코멘트', () => {
  it('코멘트가 null이면 카드를 숨긴다', async () => {
    const { render } = jest.requireActual<typeof import('@testing-library/react-native')>(
      '@testing-library/react-native',
    );
    await render(<CommentCard comment={null} />);
    expect(screen.queryByTestId('ai-comment')).toBeNull();
    await render(<CommentCard comment="카페 지출이 지난주보다 늘었어요." />);
    expect(screen.getByTestId('ai-comment')).toBeOnTheScreen();
  });
});
