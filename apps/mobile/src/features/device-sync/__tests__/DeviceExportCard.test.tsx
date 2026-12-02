import { fireEvent, screen, waitFor, within } from '@testing-library/react-native';
import { Alert } from 'react-native';

import type { AgentConfig } from '@/features/types';
import { mockApi, renderScreen } from '@/testing/render';

import { DeviceExportCard } from '../components/DeviceExportCard';
import { requestDevicePermission } from '../device';
import { mappingToConfig } from '../mapping';
import { syncDeviceExports } from '../sync';
import { REM_MAPPING, TASKS } from '../testFixtures';

jest.mock('../device', () => ({ requestDevicePermission: jest.fn() }));
jest.mock('../sync', () => ({
  ...jest.requireActual('../sync'),
  syncDeviceExports: jest.fn(),
}));

const CONFIG = {
  name: '할 일',
  triggers: [{ type: 'manual_input', accepts: ['text'] }],
  steps: [],
  outputs: [],
  collections: [TASKS],
} as AgentConfig;

function proposal(outputs: AgentConfig['outputs'], id: string | null = 'p1') {
  return {
    proposal_id: id,
    base_version_id: 11,
    base_version: 2,
    patch: [],
    new_config: { ...CONFIG, outputs },
    diff_summary: ['추가: 기기 내보내기 (컬렉션 tasks · 내보낼 곳 reminders)'],
    unsupported: [],
    expires_at: null,
  };
}

beforeEach(() => {
  jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
  jest.mocked(requestDevicePermission).mockResolvedValue('granted');
  jest.mocked(syncDeviceExports).mockResolvedValue({ status: 'no-mappings', at: '' });
});

it('매핑을 골라 수정안 → diff 미리보기 → 확인으로 새 버전을 만들고 동기화한다', async () => {
  const exact = [{ block: 'device_export', config: mappingToConfig(REM_MAPPING), trigger: null }];
  const { calls } = mockApi({
    'POST /agents/1/edit/propose': proposal(exact),
    'POST /agents/1/edit/confirm': { id: 12, agent_id: 1, version: 3 },
  });
  await renderScreen(<DeviceExportCard agentId={1} config={CONFIG} />);
  expect(screen.getByText('폰으로 내보내지 않아요')).toBeOnTheScreen();

  await fireEvent.press(screen.getByTestId('device-export-edit-tasks'));
  // iOS(jest 기본)에서는 bool 필드가 있으면 미리알림·완료 필드를 미리 골라 둔다.
  expect(screen.getByTestId('mapping-role-done_field')).toBeOnTheScreen();
  await fireEvent.press(within(screen.getByTestId('mapping-role-notes_field')).getByText('메모'));
  await fireEvent.press(screen.getByTestId('mapping-propose'));

  expect(await screen.findByTestId('mapping-proposal')).toBeOnTheScreen();
  const propose = calls.find((c) => c.path === '/agents/1/edit/propose');
  expect((propose?.body as { message: string }).message).toContain(
    JSON.stringify(mappingToConfig(REM_MAPPING)),
  );
  expect(screen.queryByTestId('mapping-mismatch')).toBeNull();

  await fireEvent.press(screen.getByTestId('mapping-apply'));
  await waitFor(() => expect(syncDeviceExports).toHaveBeenCalled());
  expect(calls.some((c) => c.path === '/agents/1/edit/confirm')).toBe(true);
  expect(requestDevicePermission).toHaveBeenCalledWith('reminders');
});

it('편집기가 요청과 다른 수정안을 만들면 적용을 막는다', async () => {
  const wrong = [
    {
      block: 'device_export',
      config: { ...mappingToConfig(REM_MAPPING), title_field: 'tags' },
      trigger: null,
    },
  ];
  const { calls } = mockApi({ 'POST /agents/1/edit/propose': proposal(wrong) });
  await renderScreen(<DeviceExportCard agentId={1} config={CONFIG} />);
  await fireEvent.press(screen.getByTestId('device-export-edit-tasks'));
  await fireEvent.press(within(screen.getByTestId('mapping-role-notes_field')).getByText('메모'));
  await fireEvent.press(screen.getByTestId('mapping-propose'));

  expect(await screen.findByTestId('mapping-mismatch')).toBeOnTheScreen();
  await fireEvent.press(screen.getByTestId('mapping-apply'));
  expect(calls.some((c) => c.path === '/agents/1/edit/confirm')).toBe(false);
});

it('이미 매핑이 있으면 요약을 보여주고 끌 수 있다', async () => {
  const config = {
    ...CONFIG,
    outputs: [{ block: 'device_export', config: mappingToConfig(REM_MAPPING) }],
  } as AgentConfig;
  const { calls } = mockApi({ 'POST /agents/1/edit/propose': proposal([]) });
  await renderScreen(<DeviceExportCard agentId={1} config={config} />);
  expect(
    screen.getByText('미리알림 · 제목 제목 · 마감 마감 · 완료 완료 · 메모 메모'),
  ).toBeOnTheScreen();

  await fireEvent.press(screen.getByTestId('device-export-edit-tasks'));
  await fireEvent.press(screen.getByTestId('mapping-disable'));
  expect(await screen.findByTestId('mapping-proposal')).toBeOnTheScreen();
  const propose = calls.find((c) => c.path === '/agents/1/edit/propose');
  expect((propose?.body as { message: string }).message).toContain('삭제해줘');
  expect(screen.queryByTestId('mapping-mismatch')).toBeNull();
});
