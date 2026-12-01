import type { PlanKind } from './types';

export type ChannelId = 'class' | 'assignment' | 'briefing' | 'reminder' | 'report';

export interface ChannelSpec {
  id: ChannelId;
  name: string;
  description: string;
  /** Android importance: 4 = DEFAULT, 5 = HIGH (expo-notifications AndroidImportance 값과 같다). */
  importance: 'DEFAULT' | 'HIGH';
}

/** 안드로이드 알림 채널. 사용자가 시스템 설정에서 종류별로 끌 수 있다. */
export const CHANNELS: readonly ChannelSpec[] = [
  { id: 'class', name: '수업', description: '수업 시작 전 알림', importance: 'HIGH' },
  { id: 'assignment', name: '과제', description: '과제 마감 알림', importance: 'HIGH' },
  {
    id: 'briefing',
    name: '아침 브리핑',
    description: '오늘의 수업·마감 요약',
    importance: 'DEFAULT',
  },
  {
    id: 'reminder',
    name: '반복 알림',
    description: '에이전트가 정한 시각마다 울리는 알림',
    importance: 'HIGH',
  },
  {
    id: 'report',
    name: '리포트',
    description: '주간·월간 가계부 리포트와 예산 알림',
    importance: 'DEFAULT',
  },
];

/** 서버 푸시(리포트·예산 알림)가 쓰는 채널. */
export const REPORT_CHANNEL: ChannelId = 'report';

/** 알림 종류 → 채널. 브리핑은 서버가 아직 'other'로 보내므로 같은 채널로 묶는다. */
export function channelForKind(kind: PlanKind): ChannelId {
  switch (kind) {
    case 'class':
      return 'class';
    case 'assignment':
      return 'assignment';
    case 'reminder':
      return 'reminder';
    default:
      return 'briefing';
  }
}
