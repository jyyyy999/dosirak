import { parseDiffLine } from '../diffSummary';

describe('parseDiffLine', () => {
  it('"라벨: 전 → 후"를 나눈다', () => {
    expect(parseDiffLine('예산 알림 · 월 예산: 500,000원 → 400,000원')).toMatchObject({
      label: '예산 알림 · 월 예산',
      before: '500,000원',
      after: '400,000원',
    });
  });

  it('추가·삭제는 한쪽만 채운다', () => {
    expect(parseDiffLine('추가: 월간 리포트 (상위 가맹점 수 5)')).toMatchObject({
      label: '추가',
      before: null,
      after: '월간 리포트 (상위 가맹점 수 5)',
    });
    expect(parseDiffLine('트리거 삭제: 예약 실행(매일 21시)')).toMatchObject({
      before: '예약 실행(매일 21시)',
      after: null,
    });
  });

  it('순서 변경은 나누지 않는다', () => {
    expect(parseDiffLine('실행 순서 변경: A → B → C')).toMatchObject({
      before: null,
      after: null,
      text: '실행 순서 변경: A → B → C',
    });
  });
});
