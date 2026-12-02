/**
 * 기기 내보내기(B1b) 공개 진입점.
 *
 * 어떤 컬렉션이든 매핑 {target, title_field, start_field, end_field?, done_field?, notes_field?}만
 * 정하면 폰의 'dosirak' 캘린더 일정·(iOS) 미리알림과 양방향으로 맞춘다. 매핑은 서버 에이전트 설정
 * (outputs의 device_export)에 저장되므로 버전·롤백·"말로 바꾸기"를 그대로 쓴다.
 *
 * - app/_layout.tsx: `useDeviceSync()` 한 번 호출(시작·포그라운드·기록 변경 때 동기화)
 * - 에이전트 상세: `<DeviceExportCard />`, 설정: `<DeviceSyncSettingsCard />`
 */
export { DeviceExportCard } from './components/DeviceExportCard';
export { DeviceSyncSettingsCard } from './components/DeviceSyncSettingsCard';
export { useDeviceSync } from './hooks';
export { syncDeviceExports, useDeviceSyncStatus } from './sync';
export type { DeviceSyncResult, MappingStatus } from './sync';
export * from './mapping';
export type * from './types';
