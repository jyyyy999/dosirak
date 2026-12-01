import type { AgentConfig, BlockMetadata } from '@/features/types';

export const SAMPLE_LEDGER_CONFIG: AgentConfig = {
  name: '가계부',
  triggers: [
    { type: 'manual_input', accepts: ['sms_text', 'statement_file', 'receipt_image'] },
    { type: 'data_changed', entity: 'transactions' },
  ],
  steps: [
    { block: 'sms_parse', config: {} },
    { block: 'csv_parse', config: {} },
    { block: 'receipt_extract', config: {} },
    { block: 'categorize', config: { use_llm: true } },
    { block: 'save_transactions', config: { min_confidence: 0.7 } },
  ],
  outputs: [
    {
      block: 'weekly_report',
      config: {},
      trigger: { type: 'schedule', cron: '0 21 * * sun', timezone: 'Asia/Seoul' },
    },
    { block: 'budget_alert', config: { monthly_budget: 500000, thresholds_percent: [80, 100] } },
  ],
};

export const blocks: BlockMetadata[] = [
  { name: 'sms_parse', label: '결제 문자 읽기' },
  { name: 'csv_parse', label: '카드 명세서 읽기' },
  { name: 'receipt_extract', label: '영수증 인식' },
  { name: 'categorize', label: '카테고리 분류' },
  { name: 'save_transactions', label: '거래 저장' },
  { name: 'weekly_report', label: '주간 리포트' },
  { name: 'budget_alert', label: '예산 알림' },
].map((item) => ({
  ...item,
  description: item.label + ' 설명',
  config_schema:
    item.name === 'budget_alert'
      ? {
          properties: {
            monthly_budget: { description: '월 예산(원)' },
            thresholds_percent: { description: '알림 기준(%)' },
          },
        }
      : {},
}));
