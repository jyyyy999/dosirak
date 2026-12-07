import type { AgentConfig, BlockMetadata, Trigger } from '@/features/types';
import { formatWon } from './format';

export const INPUT_KIND_LABELS: Record<string, string> = {
  sms_text: '결제 문자',
  statement_file: '카드 명세서',
  receipt_image: '영수증 사진',
};

const CHANGE_SUBJECTS: Record<Extract<Trigger, { type: 'data_changed' }>['entity'], string> = {
  transactions: '거래가',
  courses: '수업이',
  assignments: '과제가',
  category_rules: '분류 규칙이',
};

export const TEMPLATE_LABELS: Record<
  string,
  { title: string; description: string; emoji: string }
> = {
  ledger: {
    title: '가계부',
    description: '결제 문자·영수증·명세서로 지출을 정리하고 리포트를 받아요',
    emoji: '💳',
  },
  class_alarm: {
    title: '수업·과제 알림',
    description: '수업 시작 전, 과제 마감 전에 알려줘요',
    emoji: '📚',
  },
};

export function blockLabel(block: string, blocks: BlockMetadata[]): string {
  return blocks.find((item) => item.name === block)?.label ?? block;
}

/** 재료가 아닌 AI 사용처(서버 LLMUsage.block)의 사용자 이름. 개발 용어를 보이지 않는다. */
const USAGE_LABELS: Record<string, string> = {
  editor: '말로 바꾸기',
  composer: '말로 만들기',
};

/** AI 사용 내역 줄 이름: 재료면 재료 이름, 편집기·만들기는 기능 이름, 모르면 "기타". */
export function usageLabel(key: string, blocks: BlockMetadata[]): string {
  const known = USAGE_LABELS[key];
  if (known) return known;
  const label = blockLabel(key, blocks);
  return label === key ? '기타' : label;
}

export function formatValue(value: unknown, unit = ''): string {
  if (value === null || value === undefined) {
    return '없음';
  }
  if (typeof value === 'boolean') {
    return value ? '켜짐' : '꺼짐';
  }
  if (typeof value === 'number') {
    if (unit === '원') {
      return formatWon(value);
    }
    const text = Number.isInteger(value) ? value.toLocaleString('en-US') : String(value);
    return `${text}${unit}`;
  }
  if (typeof value === 'string') {
    return value === '' ? '(빈 값)' : value;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) {
      return '없음';
    }
    return value.map((item) => formatValue(item, unit)).join(', ');
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0) {
      return '없음';
    }
    return entries.map(([k, v]) => `${k} ${formatValue(v, unit)}`).join(', ');
  }
  return String(value);
}

const DOW_ORDER = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const DOW_KO = ['월', '화', '수', '목', '금', '토', '일'];

function dowText(field: string): string | null {
  const days = new Set<string>();
  for (const part of field.split(',')) {
    if (part === '*') {
      return null;
    }
    if (part.includes('-')) {
      const [start, end] = part.split('-') as [string, string];
      const i = DOW_ORDER.indexOf(start);
      const j = DOW_ORDER.indexOf(end);
      if (i < 0 || j < 0 || i > j) {
        return null;
      }
      DOW_ORDER.slice(i, j + 1).forEach((d) => days.add(d));
    } else if (DOW_ORDER.includes(part)) {
      days.add(part);
    } else {
      return null;
    }
  }
  if (days.size === 7) {
    return '매일';
  }
  if (days.size === 5 && DOW_ORDER.slice(0, 5).every((d) => days.has(d))) {
    return '평일';
  }
  if (days.size === 2 && days.has('sat') && days.has('sun')) {
    return '주말';
  }
  return (
    DOW_ORDER.filter((d) => days.has(d))
      .map((d) => DOW_KO[DOW_ORDER.indexOf(d)])
      .join('·') + '요일'
  );
}

/** "0 21 * * sun" → "일요일 21시". 흔한 형태만 바꾸고 나머지는 원문. */
export function humanizeCron(expr: string): string {
  const fallback = `cron '${expr}'`;
  const fields = expr.trim().split(/\s+/);
  if (fields.length !== 5) {
    return fallback;
  }
  const [minute, hour, dom, month, dow] = fields as [string, string, string, string, string];
  if (!/^\d+$/.test(minute) || !/^\d+$/.test(hour) || month !== '*') {
    return fallback;
  }
  const m = Number(minute);
  const at = `${Number(hour)}시${m ? ` ${m}분` : ''}`;
  if (dom === '*' && dow === '*') {
    return `매일 ${at}`;
  }
  if (dom === '*') {
    const days = dowText(dow);
    return days ? `${days} ${at}` : fallback;
  }
  if (dow === '*' && /^\d+$/.test(dom)) {
    return `매월 ${Number(dom)}일 ${at}`;
  }
  return fallback;
}

export function describeTrigger(trigger: Trigger | null | undefined): string {
  if (!trigger) {
    return '함께 실행';
  }
  switch (trigger.type) {
    case 'manual_input': {
      const kinds = (trigger.accepts ?? []).map((k) => INPUT_KIND_LABELS[k] ?? k);
      return kinds.length ? `직접 입력할 때 (${kinds.join(', ')})` : '직접 입력할 때';
    }
    case 'schedule':
      return `예약 · ${humanizeCron(trigger.cron)}`;
    case 'data_changed':
      return `${CHANGE_SUBJECTS[trigger.entity]} 바뀔 때`;
    default:
      return '알 수 없는 트리거';
  }
}

export type ConfigField = { key: string; label: string; value: string; hint?: string };
export type ConfigBlockCard = {
  key: string;
  index: number;
  block: string;
  label: string;
  summary: string;
  fields: ConfigField[];
  /** outputs의 예약 실행. 없으면 steps 뒤에 이어서 실행된다. */
  when?: string;
};
export type ConfigView = {
  name: string;
  triggers: string[];
  steps: ConfigBlockCard[];
  outputs: ConfigBlockCard[];
};

function blockCard(
  blocks: BlockMetadata[],
  prefix: string,
  index: number,
  block: string,
  config: Record<string, unknown> | undefined,
): ConfigBlockCard {
  const meta = blocks.find((item) => item.name === block);
  const properties = meta?.config_schema.properties as
    Record<string, { description?: string }> | undefined;
  const fields = Object.entries(config ?? {}).map(([key, value]) => {
    const description = properties?.[key]?.description ?? key;
    const match = /^([^(.]+?)(?:\s*\(([^)]*)\))?(?:\.|$)/.exec(description);
    const unit = match?.[2];
    return {
      key,
      label: match?.[1]?.trim() ?? description,
      value: formatValue(value, unit && !/\d/.test(unit) ? unit : ''),
    };
  });
  return {
    key: `${prefix}-${index}`,
    index,
    block,
    label: meta?.label ?? block,
    summary: meta?.description ?? '',
    fields,
  };
}

export function describeConfig(config: AgentConfig, blocks: BlockMetadata[]): ConfigView {
  return {
    name: config.name,
    triggers: (config.triggers ?? []).map((t) => describeTrigger(t)),
    steps: (config.steps ?? []).map((s, i) => blockCard(blocks, 'step', i, s.block, s.config)),
    outputs: (config.outputs ?? []).map((o, i) => ({
      ...blockCard(blocks, 'output', i, o.block, o.config),
      when: o.trigger ? describeTrigger(o.trigger) : '단계가 끝나면 이어서',
    })),
  };
}

/** 에이전트가 직접 입력으로 받는 종류(가계부 추가 시트에서 쓴다). */
export function acceptedInputs(config: AgentConfig | null | undefined): string[] {
  const manual = (config?.triggers ?? []).find((t) => t.type === 'manual_input');
  return manual && manual.type === 'manual_input' ? (manual.accepts ?? []) : [];
}
