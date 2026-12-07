import type { AgentConfig } from '../../types';
import { slotGroup } from '../sentence';

const config = {
  name: '카페 알림',
  triggers: [{ type: 'schedule', cron: '0 9 * * *' }],
  steps: [
    { block: 'condition', config: { expression: '카페 > 30000' } },
    { block: 'threshold_alert', config: { threshold: 30000 } },
  ],
  outputs: [
    {
      block: 'digest_report',
      config: { period: 'week' },
      trigger: { type: 'schedule', cron: '0 21 * * sun' },
    },
  ],
} as unknown as AgentConfig;

describe('고급 화면 빈칸 묶음', () => {
  it('시작은 언제, 조건 재료는 이럴 때만, 나머지는 이렇게', () => {
    expect(slotGroup(config, ['triggers', 0, 'cron'])).toBe('when');
    expect(slotGroup(config, ['steps', 0, 'config', 'expression'])).toBe('only');
    expect(slotGroup(config, ['steps', 1, 'config', 'threshold'])).toBe('do');
    expect(slotGroup(config, ['outputs', 0, 'config', 'period'])).toBe('do');
    expect(slotGroup(config, ['outputs', 0, 'trigger', 'cron'])).toBe('when');
    expect(slotGroup(config, ['name'])).toBe('do');
  });
});
