/**
 * 아직 501이거나 라우트가 없는 API의 개발용 목업.
 *
 * TODO(w8): W1(/agents 조회·실행), F2(/transactions), W6(/courses, /assignments)가 구현되면
 * api.ts의 mockable() 대체가 더 이상 일어나지 않는다. 통합 때 이 파일과 mockable()을 지운다.
 * 테스트 샘플에는 실명·실제 카드번호를 넣지 않는다.
 */
import { ApiError } from '@/api/client';
import { seoulDateKey, seoulToIso } from '@/lib/format';

import type {
  AgentConfig,
  AgentDetail,
  AgentOut,
  AgentUpdate,
  AgentVersion,
  Assignment,
  AssignmentCreate,
  AssignmentUpdate,
  Course,
  CourseCreate,
  CourseUpdate,
  RunOut,
  RunOutputSummary,
  Transaction,
  TransactionCandidate,
  TransactionConfirmResponse,
  TransactionCreate,
  TransactionUpdate,
} from './types';

const DAY_MS = 24 * 60 * 60 * 1000;

type MockState = {
  nextId: number;
  agents: AgentDetail[];
  runs: RunOut[];
  transactions: Transaction[];
  courses: Course[];
  assignments: Assignment[];
};

function daysAgoIso(days: number, clock: string): string {
  return seoulToIso(seoulDateKey(new Date(Date.now() - days * DAY_MS)), clock);
}

function seedTransactions(): Transaction[] {
  const rows: [number, string, number, string, string][] = [
    [0, '08:40', 4500, '스타벅스', '카페'],
    [0, '12:30', 9000, '학생식당', '식비'],
    [1, '19:10', 32000, '편의점', '생활'],
    [1, '09:05', 1450, '지하철', '교통'],
    [2, '20:00', 15000, '영화관', '문화'],
    [3, '13:00', 11000, '김밥집', '식비'],
    [5, '18:20', -4500, '스타벅스', '카페'],
  ];
  return rows.map(([days, clock, amount, merchant, category], i) => ({
    id: 1000 + i,
    occurred_at: daysAgoIso(days, clock),
    amount,
    merchant,
    category,
    payment_method: '체크카드',
    source: 'sms',
    memo: null,
    created_at: daysAgoIso(days, clock),
  }));
}

function seedCourses(): Course[] {
  return [
    {
      id: 2001,
      name: '자료구조',
      weekday: 0,
      start_time: '09:00:00',
      end_time: '10:15:00',
      room: '공학관 301',
      notify_before_min: 10,
    },
    {
      id: 2002,
      name: '확률과 통계',
      weekday: 1,
      start_time: '13:30:00',
      end_time: '14:45:00',
      room: '자연관 105',
      notify_before_min: 10,
    },
    {
      id: 2003,
      name: '자료구조',
      weekday: 2,
      start_time: '09:00:00',
      end_time: '10:15:00',
      room: '공학관 301',
      notify_before_min: 10,
    },
    {
      id: 2004,
      name: '글쓰기',
      weekday: 3,
      start_time: '15:00:00',
      end_time: '16:50:00',
      room: '인문관 210',
      notify_before_min: 15,
    },
  ];
}

function seedAssignments(): Assignment[] {
  return [
    {
      id: 3001,
      course_id: 2001,
      title: '연결 리스트 구현 과제',
      due_at: daysAgoIso(-1, '23:59'),
      done: false,
    },
    {
      id: 3002,
      course_id: 2004,
      title: '서평 초안 제출',
      due_at: daysAgoIso(-4, '18:00'),
      done: false,
    },
    {
      id: 3003,
      course_id: 2002,
      title: '1장 연습문제',
      due_at: daysAgoIso(2, '23:59'),
      done: true,
    },
  ];
}

function initialState(): MockState {
  return {
    nextId: 5000,
    agents: [],
    runs: [],
    transactions: seedTransactions(),
    courses: seedCourses(),
    assignments: seedAssignments(),
  };
}

let state: MockState = initialState();

/** 테스트용 초기화 */
export function resetMockDb(): void {
  state = initialState();
}

function nextId(): number {
  state.nextId += 1;
  return state.nextId;
}

function notFound(what: string): never {
  throw new ApiError(404, `${what}을(를) 찾을 수 없습니다.`);
}

// --- agents ------------------------------------------------------------------

/** 서버 POST /agents는 동작하므로, 만든 에이전트를 기억해 목록·상세 목업에 쓴다. */
export function rememberAgent(agent: AgentDetail): void {
  state.agents = [agent, ...state.agents.filter((a) => a.id !== agent.id)];
}

/** 편집 확정·롤백으로 새 버전이 생기면 상세 목업의 설정도 바꾼다. */
export function applyVersion(agentId: number, version: AgentVersion): void {
  state.agents = state.agents.map((a) =>
    a.id === agentId
      ? {
          ...a,
          config: version.config,
          current_version: version.version,
          current_version_id: version.id,
        }
      : a,
  );
}

export function listAgents(): AgentOut[] {
  return state.agents.map(({ config: _config, current_version: _v, ...rest }) => rest);
}

export function getAgent(id: number): AgentDetail {
  return state.agents.find((a) => a.id === id) ?? notFound('에이전트');
}

export function updateAgent(id: number, body: AgentUpdate): AgentOut {
  const agent = getAgent(id);
  const updated: AgentDetail = {
    ...agent,
    name: body.name ?? agent.name,
    enabled: body.enabled ?? agent.enabled,
  };
  rememberAgent(updated);
  const { config: _c, current_version: _v, ...out } = updated;
  return out;
}

export function deleteAgent(id: number): void {
  state.agents = state.agents.filter((a) => a.id !== id);
}

export function listRuns(agentId: number): RunOut[] {
  return state.runs.filter((r) => r.agent_id === agentId);
}

// --- run ---------------------------------------------------------------------

function candidate(
  partial: Partial<TransactionCandidate> & Pick<TransactionCandidate, 'merchant' | 'amount'>,
): TransactionCandidate {
  return {
    occurred_at: new Date().toISOString(),
    category: null,
    payment_method: null,
    source: 'manual',
    memo: null,
    dedup_hash: null,
    confidence: 0.9,
    pending_reason: '저장 전 확인이 켜져 있어요',
    ...partial,
  };
}

/** 결제 문자에서 금액·가맹점을 대충 뽑는다(목업 전용, 실제 파서는 서버 sms_parse). */
export function mockParseSms(text: string): {
  pending: TransactionCandidate[];
  failures: { message_index: number; reason: string }[];
} {
  const messages = text
    .split(/\n\s*\n/)
    .map((m) => m.trim())
    .filter(Boolean);
  const pending: TransactionCandidate[] = [];
  const failures: { message_index: number; reason: string }[] = [];
  messages.forEach((message, index) => {
    const amount = /(-?[0-9][0-9,]*)\s*원/.exec(message);
    if (!amount?.[1]) {
      failures.push({ message_index: index, reason: '금액을 찾지 못했어요' });
      return;
    }
    const lines = message.split('\n').map((l) => l.trim());
    const merchant =
      lines.filter((l) => l && !/원|승인|\[|\d{2}[/:]\d{2}/.test(l)).pop() ?? '알 수 없는 가맹점';
    const value = Number.parseInt(amount[1].replace(/,/g, ''), 10);
    pending.push(
      candidate({
        merchant,
        amount: /취소/.test(message) ? -Math.abs(value) : value,
        source: 'sms',
        category: /카페|커피|스타벅스/.test(message) ? '카페' : null,
      }),
    );
  });
  return { pending, failures };
}

export function runAgent(agentId: number, input: Record<string, unknown>): RunOut {
  const agent = getAgent(agentId);
  let summary: RunOutputSummary = {};
  const keys = Object.keys(input);
  if (typeof input.sms_text === 'string') {
    const parsed = mockParseSms(input.sms_text);
    summary = {
      saved_transaction_ids: [],
      pending: parsed.pending,
      parse_failures: parsed.failures,
    };
  } else if ('statement_file' in input) {
    summary = {
      saved_transaction_ids: [],
      pending: [
        candidate({
          merchant: '온라인서점',
          amount: 18000,
          source: 'csv',
          category: '교육',
          occurred_at: daysAgoIso(3, '21:00'),
        }),
        candidate({
          merchant: '스타벅스',
          amount: 4500,
          source: 'csv',
          category: '카페',
          occurred_at: daysAgoIso(0, '08:40'),
        }),
      ],
    };
  } else if ('receipt_image' in input) {
    summary = {
      saved_transaction_ids: [],
      pending: [
        candidate({
          merchant: '동네마트',
          amount: 23800,
          source: 'receipt',
          confidence: 0.55,
          pending_reason: '금액을 확실히 읽지 못했어요',
        }),
      ],
    };
  } else {
    summary = { notifications: [] };
  }
  const now = new Date().toISOString();
  const run: RunOut = {
    id: nextId(),
    agent_id: agentId,
    version_id: agent.current_version_id ?? 0,
    trigger: 'manual_input',
    status: 'succeeded',
    input_summary: `입력 항목 ${keys.length}개`,
    output_summary: summary as Record<string, unknown>,
    error: null,
    started_at: now,
    finished_at: now,
  };
  state.runs = [run, ...state.runs];
  return run;
}

// --- transactions -------------------------------------------------------------

export function listTransactions(from?: string, to?: string): Transaction[] {
  return state.transactions
    .filter((t) => (!from || t.occurred_at >= from) && (!to || t.occurred_at < to))
    .sort((a, b) => (a.occurred_at < b.occurred_at ? 1 : -1));
}

export function createTransaction(body: TransactionCreate): Transaction {
  const row: Transaction = {
    id: nextId(),
    occurred_at: body.occurred_at,
    amount: body.amount,
    merchant: body.merchant,
    category: body.category ?? null,
    payment_method: body.payment_method ?? null,
    source: 'manual',
    memo: body.memo ?? null,
    created_at: new Date().toISOString(),
  };
  state.transactions = [row, ...state.transactions];
  return row;
}

export function updateTransaction(id: number, body: TransactionUpdate): Transaction {
  const row = state.transactions.find((t) => t.id === id) ?? notFound('거래');
  const updated: Transaction = {
    ...row,
    ...Object.fromEntries(Object.entries(body).filter(([, v]) => v !== undefined)),
  };
  state.transactions = state.transactions.map((t) => (t.id === id ? updated : t));
  return updated;
}

export function deleteTransaction(id: number): void {
  state.transactions = state.transactions.filter((t) => t.id !== id);
}

export function confirmTransactions(
  candidates: TransactionCandidate[],
): TransactionConfirmResponse {
  const saved: Transaction[] = [];
  let skipped = 0;
  for (const c of candidates) {
    const dup = state.transactions.some(
      (t) => t.amount === c.amount && t.merchant === c.merchant && t.occurred_at === c.occurred_at,
    );
    if (dup) {
      skipped += 1;
      continue;
    }
    const row: Transaction = {
      id: nextId(),
      occurred_at: c.occurred_at,
      amount: c.amount,
      merchant: c.merchant,
      category: c.category ?? null,
      payment_method: c.payment_method ?? null,
      source: c.source,
      memo: c.memo ?? null,
      created_at: new Date().toISOString(),
    };
    state.transactions = [row, ...state.transactions];
    saved.push(row);
  }
  return { saved, skipped_duplicates: skipped };
}

// --- schedule ------------------------------------------------------------------

export function listCourses(): Course[] {
  return [...state.courses];
}

export function createCourse(body: CourseCreate): Course {
  const row: Course = {
    id: nextId(),
    name: body.name,
    weekday: body.weekday,
    start_time: body.start_time,
    end_time: body.end_time,
    room: body.room ?? null,
    notify_before_min: body.notify_before_min ?? 10,
  };
  state.courses = [...state.courses, row];
  return row;
}

export function updateCourse(id: number, body: CourseUpdate): Course {
  const row = state.courses.find((c) => c.id === id) ?? notFound('수업');
  const updated: Course = {
    ...row,
    ...Object.fromEntries(Object.entries(body).filter(([, v]) => v !== undefined)),
  };
  state.courses = state.courses.map((c) => (c.id === id ? updated : c));
  return updated;
}

export function deleteCourse(id: number): void {
  state.courses = state.courses.filter((c) => c.id !== id);
  state.assignments = state.assignments.map((a) =>
    a.course_id === id ? { ...a, course_id: null } : a,
  );
}

export function listAssignments(): Assignment[] {
  return [...state.assignments].sort((a, b) => (a.due_at < b.due_at ? -1 : 1));
}

export function createAssignment(body: AssignmentCreate): Assignment {
  const row: Assignment = {
    id: nextId(),
    course_id: body.course_id ?? null,
    title: body.title,
    due_at: body.due_at,
    done: body.done ?? false,
  };
  state.assignments = [...state.assignments, row];
  return row;
}

export function updateAssignment(id: number, body: AssignmentUpdate): Assignment {
  const row = state.assignments.find((a) => a.id === id) ?? notFound('과제');
  const updated: Assignment = {
    ...row,
    ...Object.fromEntries(Object.entries(body).filter(([, v]) => v !== undefined)),
  };
  state.assignments = state.assignments.map((a) => (a.id === id ? updated : a));
  return updated;
}

export function deleteAssignment(id: number): void {
  state.assignments = state.assignments.filter((a) => a.id !== id);
}

/** 목업 템플릿(서버 /templates가 동작하므로 테스트에서만 쓴다). */
export const SAMPLE_LEDGER_CONFIG: AgentConfig = {
  name: '가계부',
  triggers: [{ type: 'manual_input', accepts: ['sms_text', 'statement_file', 'receipt_image'] }],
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
