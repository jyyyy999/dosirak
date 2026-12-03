import { run, WORKOUT_AGENT_CONFIG } from '../fixtures';
import {
  acceptsText,
  isEstimatedField,
  isLowConfidence,
  readQuickRun,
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
