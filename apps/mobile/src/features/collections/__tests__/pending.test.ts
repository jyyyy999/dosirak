import { run, WORKOUT_AGENT_CONFIG } from '../fixtures';
import {
  acceptsText,
  flipMeridiem,
  isEstimatedField,
  isLowConfidence,
  meridiemHint,
  meridiemTime,
  offsetChoices,
  offsetLabel,
  previewTitle,
  readQuickRun,
  repeatName,
  runFailureMessage,
} from '../pending';

describe('빠른 입력 결과', () => {
  it('텍스트 직접 입력을 받는 에이전트만 빠른 입력을 보여준다', () => {
    expect(acceptsText(WORKOUT_AGENT_CONFIG)).toBe(true);
    expect(
      acceptsText({
        ...WORKOUT_AGENT_CONFIG,
        triggers: [{ type: 'manual_input', accepts: ['sms_text'] }],
      }),
    ).toBe(false);
    expect(acceptsText(null)).toBe(false);
  });

  it('이 컬렉션의 후보만 꺼내고 저장 수를 센다', () => {
    const result = readQuickRun(
      run({
        saved_record_ids: [1, 2],
        records: [
          {
            collection: 'workout',
            data: { exercise: '런지' },
            pending_reason: '무게를 모르겠어요',
          },
          { collection: 'meal', data: { menu: '김밥' } },
        ],
      }),
      'workout',
    );
    expect(result.saved).toBe(2);
    expect(result.pending).toHaveLength(1);
    expect(result.pending[0]?.data?.exercise).toBe('런지');
  });

  it('결과에 기록 키가 없으면 아무것도 없다', () => {
    expect(readQuickRun(run({}), 'workout')).toEqual({ saved: 0, pending: [] });
  });

  it('추정 표시: estimated_fields, 또는 신뢰도가 낮은 후보의 값 있는 필드', () => {
    const marked = { collection: 'workout', data: { weight: 60 }, estimated_fields: ['weight'] };
    expect(isEstimatedField(marked, 'weight')).toBe(true);
    const low = { collection: 'workout', data: { exercise: '런지' }, confidence: 0.4 };
    expect(isLowConfidence(low)).toBe(true);
    expect(isEstimatedField(low, 'exercise')).toBe(true);
    expect(isEstimatedField(low, 'weight')).toBe(false);
    const sure = { collection: 'workout', data: { exercise: '런지' }, confidence: 0.95 };
    expect(isEstimatedField(sure, 'exercise')).toBe(false);
  });

  it('실패·AI 건너뜀 문구', () => {
    expect(runFailureMessage(run({}, 'failed'))).toBe('llm_extract: 실패');
    expect(runFailureMessage(run({}, 'skipped_llm'))).toContain('AI를 지금 쓸 수 없어서');
    expect(
      runFailureMessage({ ...run({}, 'skipped_llm'), error: '오늘 AI 사용량을 다 썼어요' }),
    ).toBe('오늘 AI 사용량을 다 썼어요');
    expect(runFailureMessage(run({}))).toBeNull();
  });
});

describe('입력 확인 시트', () => {
  const spec = (name: string, key: string, unit?: string) => ({
    key,
    name,
    fields: [
      {
        key: 'amount',
        label: '금액',
        type: 'integer' as const,
        unit,
        required: false,
        hidden: false,
      },
    ],
  });

  it('냉장고 종류로 제목을 고른다', () => {
    expect(previewTitle(spec('가계부', 'ledger', '원'))).toBe('새 지출');
    expect(previewTitle(spec('할 일', 'todo'))).toBe('새 할 일');
    expect(previewTitle(spec('일정', 'schedule'))).toBe('새 일정');
    expect(previewTitle(spec('운동', 'workout', 'kg'))).toBe('새 운동 기록');
    expect(previewTitle(spec('운동 기록', 'workout', 'kg'))).toBe('새 운동 기록');
  });

  // 2026-12-08 16:00 KST = 07:00Z, 04:00 KST = 전날 19:00Z
  const PM = '2026-12-08T07:00:00.000Z';
  const AM = '2026-12-07T19:00:00.000Z';

  it('오전·오후 없이 1~12시만 말하면 반대쪽을 알려준다', () => {
    expect(meridiemHint('내일 4시 조별 모임', PM)).toBe('오전이었다면 시간을 눌러 바꾸세요.');
    expect(meridiemHint('내일 4:30 조별 모임', AM)).toBe('오후였다면 시간을 눌러 바꾸세요.');
  });

  it('오전·오후를 말했거나 시각이 없으면 알려주지 않는다', () => {
    expect(meridiemHint('내일 오후 4시 조별 모임', PM)).toBeNull();
    expect(meridiemHint('저녁 7시 약속', PM)).toBeNull();
    expect(meridiemHint('16시 회의', PM)).toBeNull();
    expect(meridiemHint('점심 김밥 4,500원', PM)).toBeNull();
    expect(meridiemHint('내일 4시', null)).toBeNull();
    expect(meridiemHint(undefined, PM)).toBeNull();
  });

  it('오전·오후를 바꾸고 12시간제로 보여준다', () => {
    expect(meridiemTime(PM)).toBe('오후 4:00');
    expect(flipMeridiem(PM)).toBe('2026-12-07T19:00:00.000Z');
    expect(meridiemTime(flipMeridiem(PM))).toBe('오전 4:00');
    expect(flipMeridiem(AM)).toBe(PM);
    expect(meridiemTime('2026-12-08T03:05:00.000Z')).toBe('오후 12:05');
  });
});

describe('알림 시점·반복 표시', () => {
  it('offsetLabel', () => {
    expect(offsetLabel(30)).toBe('30분 전');
    expect(offsetLabel(60)).toBe('1시간 전');
    expect(offsetLabel(90)).toBe('1시간 30분 전');
    expect(offsetLabel(1440)).toBe('하루 전');
    expect(offsetLabel(2880)).toBe('2일 전');
    expect(offsetLabel(1500)).toBe('1일 1시간 전');
  });

  it('offsetChoices는 원문 값을 넣어 정렬한다', () => {
    expect(offsetChoices(45)).toEqual([10, 30, 45, 60, 120, 1440]);
    expect(offsetChoices(30)).toEqual([10, 30, 60, 120, 1440]);
    expect(offsetChoices(null)).toEqual([10, 30, 60, 120, 1440]);
  });

  it('repeatName', () => {
    expect(repeatName('weekly')).toBe('매주');
    expect(repeatName('yearly')).toBe('매년');
  });
});
