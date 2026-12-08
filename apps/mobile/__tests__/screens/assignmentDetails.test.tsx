import { screen } from '@testing-library/react-native';

import AssignmentEditScreen, { sourceFooter } from '@/../app/timetable/assignment';
import { mockApi, renderScreen } from '@/testing/render';

const mockParams: { id?: string } = {};
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), navigate: jest.fn(), back: jest.fn() }),
  useLocalSearchParams: () => mockParams,
  Stack: { Screen: () => null },
}));
jest.mock('@/notifications', () => ({ syncNotifications: jest.fn(() => Promise.resolve()) }));

const base = {
  course_id: null,
  title: '가상 기업 분석 보고서',
  due_at: '2026-12-10T14:59:00Z',
  done: false,
};

describe('과제 화면의 학교 과제 내용', () => {
  it('가져온 설명·항목·첨부 이름을 보여 주고 설명은 선택할 수 있다', async () => {
    mockParams.id = '1';
    mockApi({
      'GET /courses': [],
      'GET /assignments': [
        {
          ...base,
          id: 1,
          kind: 'report',
          description: '가상 기업을 골라 분석하세요.\n분량: A4 2쪽',
          details_json: {
            fields: [
              { label: '제목', value: '가상 기업 분석 보고서' },
              { label: '배점', value: '20' },
              { label: '제출방식', value: '파일 제출' },
            ],
            attachments: ['가짜_양식.hwp'],
          },
          submitted_at: '2026-12-05T06:20:00Z',
          source: 'syu-eclass',
          imported_at: '2026-12-06T15:30:00Z',
        },
      ],
    });
    await renderScreen(<AssignmentEditScreen />);
    const card = await screen.findByTestId('assignment-school-details');
    expect(screen.getByText('과제')).toBeOnTheScreen(); // 제목 아래 "과목 · 종류"
    expect(card).toHaveTextContent(/배점20/);
    expect(card).toHaveTextContent(/제출방식파일 제출/);
    expect(screen.getByText('가짜_양식.hwp')).toBeOnTheScreen();
    expect(card).toHaveTextContent(/제출한 시각12월 5일/);
    expect(card).not.toHaveTextContent(/제목/); // 제목은 위에 이미 있다
    // 가져온 시각은 서울 날짜로(12-06 15:30 UTC = 12-07 00:30 서울).
    expect(screen.getByText('삼육대학교 e-Class에서 12월 7일에 가져왔어요.')).toBeOnTheScreen();
    expect(screen.getByTestId('assignment-description')).toHaveTextContent(
      '가상 기업을 골라 분석하세요.\n분량: A4 2쪽',
    );
    expect(screen.getByTestId('assignment-description')).toHaveProp('selectable', true);
  });

  it('직접 추가한 과제에는 학교 과제 내용이 없다', async () => {
    mockParams.id = '2';
    mockApi({
      'GET /courses': [],
      'GET /assignments': [{ ...base, id: 2, title: '직접 넣은 과제' }],
    });
    await renderScreen(<AssignmentEditScreen />);
    await screen.findByText('수정');
    expect(screen.queryByTestId('assignment-school-details')).toBeNull();
  });

  it('가져온 시각이 없으면 어디서 가져왔는지만 쓴다', () => {
    expect(sourceFooter('syu-eclass')).toBe('삼육대학교 e-Class에서 가져왔어요.');
    expect(sourceFooter('other-school', null)).toBe('학교에서 가져왔어요.');
    expect(sourceFooter(null, '2026-12-06T15:30:00Z')).toBeNull();
  });
});
