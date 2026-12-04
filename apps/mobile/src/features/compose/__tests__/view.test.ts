import { ApiError } from '@/api/client';
import type { ComposeProposal } from '../api';
import { composeErrorMessage, composeView, EXAMPLES } from '../view';

const proposal = (over: Partial<ComposeProposal> = {}): ComposeProposal => ({
  proposal_id: 'p1',
  expires_at: '2026-12-07T00:30:00Z',
  name: '물 마시기',
  lunchbox: { id: null, name: '건강', is_new: true },
  config: { name: '물 마시기' },
  cards: [
    {
      section: 'steps',
      block: 'record_reminder',
      category: '언제',
      icon: 'bell',
      display_name: '계속 알림',
      summary: '식단의 시간이 되면',
    },
    {
      section: 'outputs',
      block: 'digest_report',
      category: '출력',
      icon: 'report',
      display_name: '기록 보고',
      summary: '오늘 물',
    },
  ],
  new_collections: [{ key: 'water', name: '물 마시기', fields: ['시각', '잔 수'] }],
  reused_collections: [{ key: 'diet', name: '식단', fields: ['이름'], collection_id: 3 }],
  unsupported: [],
  ...over,
});

it('제안을 카드·냉장고·새 기록 문구로 바꾼다', () => {
  const view = composeView(proposal());
  expect(view.box).toBe('새 도시락 「건강」에 담겨요');
  expect(view.cards.map((c) => [c.key, c.displayName, c.summary])).toEqual([
    ['steps-0', '계속 알림', '식단의 시간이 되면'],
    ['outputs-0', '기록 보고', '오늘 물'],
  ]);
  expect(view.notes).toEqual(['냉장고에서 가져옴: 식단', '새로 만들 기록: 물 마시기(시각, 잔 수)']);
  expect(view.canSave).toBe(true);
});

it('지원 안 되는 요청만 있으면 담을 수 없다', () => {
  const view = composeView(
    proposal({
      proposal_id: null,
      cards: [],
      new_collections: [],
      reused_collections: [],
      lunchbox: { id: 1, name: '기본 도시락', is_new: false },
      unsupported: ['이메일 발송(이메일을 보내는 재료가 없음)'],
    }),
  );
  expect(view.box).toBe('「기본 도시락」에 담겨요');
  expect(view.unsupported).toEqual(['아직 못 하는 일: 이메일 발송(이메일을 보내는 재료가 없음)']);
  expect(view.canSave).toBe(false);
});

it('AI 한도·키 없음·만료·중복 확정을 안내 문구로 바꾼다', () => {
  expect(composeErrorMessage(new ApiError(503, '오늘 AI 사용량을 다 썼어요'))).toBe(
    '오늘 AI 사용량을 다 썼어요',
  );
  expect(composeErrorMessage(new ApiError(503, 'AI 도우미를 지금 쓸 수 없습니다: 키 없음'))).toBe(
    'AI를 지금 쓸 수 없어요. 잠시 후 다시 시도해 주세요.',
  );
  expect(composeErrorMessage(new ApiError(409, 'x'))).toBe('이미 담은 반찬이에요.');
  expect(composeErrorMessage(new ApiError(410, 'x'))).toBe(
    '30분이 지나 만료됐어요. 다시 말해 주세요.',
  );
  expect(
    composeErrorMessage(new ApiError(422, { message: '요청을 반찬으로 만들지 못했어요.' })),
  ).toBe('요청을 반찬으로 만들지 못했어요.');
});

it('예시 칩은 세 개다', () => expect(EXAMPLES).toHaveLength(3));
