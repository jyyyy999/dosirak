import { blocks, SAMPLE_LEDGER_CONFIG } from '@/testing/ledgerFixture';

import {
  acceptedInputs,
  describeConfig,
  describeTrigger,
  formatValue,
  humanizeCron,
  usageLabel,
} from '../configView';

describe('humanizeCron', () => {
  it.each([
    ['0 21 * * sun', '일요일 21시'],
    ['0 21 * * *', '매일 21시'],
    ['30 9 * * mon-fri', '평일 9시 30분'],
    ['0 10 * * sat,sun', '주말 10시'],
    ['0 9 1 * *', '매월 1일 9시'],
    ['*/5 * * * *', "cron '*/5 * * * *'"],
  ])('%s → %s', (cron, text) => {
    expect(humanizeCron(cron)).toBe(text);
  });
});

describe('describeTrigger', () => {
  it('트리거를 한국어로 설명한다', () => {
    expect(describeTrigger({ type: 'manual_input', accepts: ['sms_text', 'receipt_image'] })).toBe(
      '직접 입력할 때 (결제 문자, 영수증 사진)',
    );
    expect(describeTrigger({ type: 'data_changed', entity: 'courses' })).toBe('수업이 바뀔 때');
  });
});

describe('formatValue', () => {
  it('단위와 불리언을 사람이 읽게 바꾼다', () => {
    expect(formatValue(500000, '원')).toBe('500,000원');
    expect(formatValue([80, 100], '%')).toBe('80%, 100%');
    expect(formatValue(true)).toBe('켜짐');
    expect(formatValue(null)).toBe('없음');
  });
});

describe('describeConfig', () => {
  it('블록 순서와 한국어 라벨·주요 값을 카드로 만든다', () => {
    const view = describeConfig(SAMPLE_LEDGER_CONFIG, blocks);
    expect(view.triggers).toEqual([
      '직접 입력할 때 (결제 문자, 카드 명세서, 영수증 사진)',
      '거래가 바뀔 때',
    ]);
    expect(view.steps.map((s) => s.label)).toEqual([
      '결제 문자 읽기',
      '카드 명세서 읽기',
      '영수증 인식',
      '카테고리 분류',
      '거래 저장',
    ]);
    const budget = view.outputs[1];
    expect(budget?.label).toBe('예산 알림');
    expect(budget?.when).toBe('단계가 끝나면 이어서');
    expect(budget?.fields).toEqual([
      { key: 'monthly_budget', label: '월 예산', value: '500,000원', hint: undefined },
      { key: 'thresholds_percent', label: '알림 기준', value: '80%, 100%', hint: undefined },
    ]);
    expect(view.outputs[0]?.when).toBe('예약 · 일요일 21시');
  });

  it('모르는 블록은 이름을 그대로 쓴다', () => {
    const view = describeConfig({ name: 'x', steps: [{ block: 'mystery', config: { a: 1 } }] }, []);
    expect(view.steps[0]?.label).toBe('mystery');
    expect(view.steps[0]?.fields[0]).toMatchObject({ label: 'a', value: '1' });
  });

  it('직접 입력으로 받는 종류를 꺼낸다', () => {
    expect(acceptedInputs(SAMPLE_LEDGER_CONFIG)).toEqual([
      'sms_text',
      'statement_file',
      'receipt_image',
    ]);
    expect(acceptedInputs(null)).toEqual([]);
  });
});

describe('usageLabel', () => {
  const blocks = [{ name: 'llm_summarize', label: '요약' }] as Parameters<typeof usageLabel>[1];
  it('재료는 재료 이름, 편집기·만들기는 기능 이름, 모르는 키는 "기타"', () => {
    expect(usageLabel('llm_summarize', blocks)).toBe('요약');
    expect(usageLabel('editor', blocks)).toBe('말로 바꾸기');
    expect(usageLabel('composer', blocks)).toBe('말로 만들기');
    expect(usageLabel('something_internal', blocks)).toBe('기타');
  });
});
