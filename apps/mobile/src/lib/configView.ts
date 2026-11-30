/**
 * 에이전트 설정(JSON)을 사람이 읽는 카드 데이터로 바꾼다.
 *
 * 블록·필드 라벨은 서버 블록 config_schema의 description을 옮겨 둔 것이다
 * (backend/app/editor/summary.py와 같은 규칙: "라벨(단위). 부가 설명").
 * TODO(w8): 블록 메타데이터 API(GET /blocks 등)가 생기면 이 표 대신 서버 값을 쓴다.
 */
import type { AgentConfig, Trigger } from '@/features/types';

import { formatWon } from './format';

type FieldMeta = { label: string; unit?: string; hint?: string };
type BlockMeta = { label: string; summary: string; fields: Record<string, FieldMeta> };

export const BLOCK_META: Record<string, BlockMeta> = {
  sms_parse: {
    label: '결제 문자 읽기',
    summary: '카드 승인 문자를 거래로 바꿔요',
    fields: {
      ignore_keywords: { label: '무시할 문자 키워드' },
      default_payment_method: { label: '기본 결제수단' },
    },
  },
  csv_parse: {
    label: '카드 명세서 읽기',
    summary: '카드사 CSV·엑셀을 거래로 바꿔요',
    fields: {
      card_company: { label: '카드사', hint: '비워 두면 자동 감지' },
      encoding: { label: '문자 인코딩', hint: '비워 두면 자동 감지' },
    },
  },
  receipt_extract: {
    label: '영수증 인식',
    summary: '영수증 사진을 AI로 읽어요',
    fields: {
      default_payment_method: { label: '기본 결제수단' },
    },
  },
  categorize: {
    label: '카테고리 분류',
    summary: '규칙과 AI로 카테고리를 붙여요',
    fields: {
      use_llm: { label: 'AI 분류 사용' },
      categories: { label: '카테고리 목록' },
    },
  },
  save_transactions: {
    label: '거래 저장',
    summary: '거래를 가계부에 저장해요',
    fields: {
      min_confidence: { label: '자동 저장 최소 신뢰도' },
      confirm_before_save: { label: '저장 전 확인' },
    },
  },
  weekly_report: {
    label: '주간 리포트',
    summary: '이번 주 지출을 정리해 알려줘요',
    fields: {
      top_merchants: { label: '상위 가맹점 수', unit: '곳' },
      use_comment: { label: 'AI 코멘트' },
      tone: { label: '말투' },
      highlight_categories: { label: '먼저 볼 카테고리' },
      compare_prev_week: { label: '지난주와 비교' },
    },
  },
  monthly_report: {
    label: '월간 리포트',
    summary: '이번 달 지출을 정리해 알려줘요',
    fields: {
      top_merchants: { label: '상위 가맹점 수', unit: '곳' },
      use_comment: { label: 'AI 코멘트' },
      tone: { label: '말투' },
      highlight_categories: { label: '먼저 볼 카테고리' },
    },
  },
  budget_alert: {
    label: '예산 알림',
    summary: '예산을 많이 쓰면 알려줘요',
    fields: {
      monthly_budget: { label: '월 예산', unit: '원' },
      category_budgets: { label: '카테고리별 예산', unit: '원' },
      thresholds_percent: { label: '알림 기준', unit: '%' },
    },
  },
  schedule_plan: {
    label: '수업·과제 알림 계획',
    summary: '시간표와 과제로 알림을 예약해요',
    fields: {
      days_ahead: { label: '미리 계획할 기간', unit: '일' },
      assignment_remind_before_hours: { label: '과제 마감 알림', unit: '시간 전' },
      briefing_enabled: { label: '아침 브리핑' },
      briefing_time: { label: '브리핑 시각' },
      briefing_on_weekends: { label: '주말에도 브리핑' },
    },
  },
  echo: {
    label: '에코(테스트)',
    summary: '입력을 그대로 돌려줘요',
    fields: { prefix: { label: '앞에 붙일 말' } },
  },
};

export const INPUT_KIND_LABELS: Record<string, string> = {
  sms_text: '결제 문자',
  statement_file: '카드 명세서',
  receipt_image: '영수증 사진',
};

const ENTITY_LABELS: Record<string, string> = {
  transactions: '거래',
  courses: '수업',
  assignments: '과제',
  category_rules: '분류 규칙',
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

export function blockLabel(block: string): string {
  return BLOCK_META[block]?.label ?? block;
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
      return `${ENTITY_LABELS[trigger.entity] ?? trigger.entity}이 바뀔 때`;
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
  prefix: string,
  index: number,
  block: string,
  config: Record<string, unknown> | undefined,
): ConfigBlockCard {
  const meta = BLOCK_META[block];
  const raw = config ?? {};
  const fields: ConfigField[] = [];
  // 설정에 적힌 값만 보여준다(나머지는 블록 기본값). 메타 순서를 먼저, 모르는 키는 뒤에.
  const known = meta ? Object.keys(meta.fields) : [];
  const keys = [
    ...known.filter((k) => k in raw),
    ...Object.keys(raw).filter((k) => !known.includes(k)),
  ];
  for (const key of keys) {
    const fieldMeta = meta?.fields[key];
    fields.push({
      key,
      label: fieldMeta?.label ?? key,
      value: formatValue(raw[key], fieldMeta?.unit),
      hint: fieldMeta?.hint,
    });
  }
  return {
    key: `${prefix}-${index}`,
    index,
    block,
    label: meta?.label ?? block,
    summary: meta?.summary ?? '',
    fields,
  };
}

export function describeConfig(config: AgentConfig): ConfigView {
  return {
    name: config.name,
    triggers: (config.triggers ?? []).map((t) => describeTrigger(t)),
    steps: (config.steps ?? []).map((s, i) => blockCard('step', i, s.block, s.config)),
    outputs: (config.outputs ?? []).map((o, i) => ({
      ...blockCard('output', i, o.block, o.config),
      when: o.trigger ? describeTrigger(o.trigger) : '단계가 끝나면 이어서',
    })),
  };
}

/** 에이전트가 직접 입력으로 받는 종류(가계부 추가 시트에서 쓴다). */
export function acceptedInputs(config: AgentConfig | null | undefined): string[] {
  const manual = (config?.triggers ?? []).find((t) => t.type === 'manual_input');
  return manual && manual.type === 'manual_input' ? (manual.accepts ?? []) : [];
}
