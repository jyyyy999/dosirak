import type { Schemas } from '@/api/client';
import type { StepSpec } from '../types';
import type { Ingredient } from './catalog';

const inputPipeline = ['text_input', 'llm_extract', 'save_records'];
const weekdays = { mon: '월', tue: '화', wed: '수', thu: '목', fri: '금', sat: '토', sun: '일' };
const dateOps = new Map([
  ['오늘', '오늘'],
  ['이번주', '이번 주'],
  ['지남', '지남'],
  ['비어있음', '비어 있음'],
]);
const comparison = new Map([
  ['!=', '제외'],
  ['<', '미만'],
  ['>', '초과'],
]);
const periods = new Map([
  ['day', '일간'],
  ['week', '주간'],
  ['month', '월간'],
]);
const aggregations = {
  weighted_avg: '가중 평균',
  goal_seek: '목표 역산',
  sum: '합계',
  avg: '평균',
  count: '개수',
  max: '최대',
  min: '최소',
};

type Values = Record<string, unknown>;
type CardStep = StepSpec & { trigger?: Schemas['ScheduleTrigger'] | null };
type CollectionLabel = {
  key: string;
  name: string;
  fields: { key: string; label: string }[];
  summaries?: Schemas['CollectionSummary'][];
};
export type CollectionLabels = CollectionLabel[];

function object(value: unknown): value is Values {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function objects(value: unknown): Values[] {
  return Array.isArray(value) ? value.filter(object) : [];
}

function field(key: unknown, collections: CollectionLabels) {
  return collections.flatMap((c) => c.fields).find((f) => f.key === key)?.label ?? '필드';
}

function collectionName(source?: CollectionLabel) {
  return source?.name ?? '대상 기록';
}

function particle(name: string, vowel: string, consonant: string) {
  const last = name.charCodeAt(name.length - 1);
  return last >= 0xac00 && last <= 0xd7a3 && (last - 0xac00) % 28 === 0 ? vowel : consonant;
}

function valueLabel(value: unknown): string {
  if (typeof value === 'boolean') return value ? '체크' : '미체크';
  if (value == null) return '없음';
  if (Array.isArray(value)) return value.map(valueLabel).join(', ');
  return String(value);
}

function rulesText(config: unknown, fields: CollectionLabels, collections: CollectionLabels) {
  if (!object(config)) return '';
  const rules = objects(config.rules).map((rule) => ruleText(rule, fields, collections));
  if (!rules.length && config.match === 'any') return '맞는 조건 없음';
  return rules.join(config.match === 'any' ? ' 또는 ' : ' 그리고 ');
}

function ruleText(rule: Values, fields: CollectionLabels, collections: CollectionLabels): string {
  const { op } = rule;
  if (op === 'exists_in' || op === 'not_exists_in') {
    const other = collections.find((c) => c.key === rule.collection);
    let name = collectionName(other);
    if (!name.endsWith('기록')) name += ' 기록';
    let day = '';
    if (rule.same_day !== false) {
      if (rule.date_field || rule.other_date_field) {
        const ownDate = rule.date_field ? field(rule.date_field, fields) : '기준 시각';
        const otherDate = rule.other_date_field
          ? field(rule.other_date_field, other ? [other] : [])
          : '기록 시각';
        day = `${ownDate}${particle(ownDate, '와', '과')} ${otherDate}${particle(otherDate, '가', '이')} 같은 날 `;
      } else day = '같은 날 ';
    }
    const filters = rulesText(rule, other ? [other] : [], collections);
    if (filters) name += `(${filters})`;
    return day + name + (op === 'exists_in' ? '이 있음' : '이 없음');
  }
  const name = field(rule.field, fields);
  const date = dateOps.get(String(op));
  if (date) return `${name} ${date}`;
  const value = valueLabel(rule.value);
  if (op === '=') return `${name}${particle(name, '가', '이')} ${value}`;
  return `${name} ${value} ${comparison.get(String(op)) ?? '조건'}`;
}

function singleOp(config: unknown) {
  const rules = objects(object(config) ? config.rules : undefined);
  return rules.length === 1 ? rules[0]?.op : undefined;
}

function when(config: unknown, fields: CollectionLabels, collections: CollectionLabels) {
  const rules = rulesText(config, fields, collections);
  if (!rules) return '항상';
  const op = singleOp(config);
  if (op === 'exists_in' || op === 'not_exists_in') return rules.slice(0, -1) + '으면';
  if (op === '=') return rules + '일 때';
  return rules + ' 조건이면';
}

function weekdayLabel(days: unknown[]) {
  const ordered = Object.entries(weekdays)
    .filter(([key]) => days.includes(key))
    .map(([, label]) => label);
  if (ordered.length === 7) return '매일';
  if (ordered.join('') === '월화수목금') return '평일';
  if (ordered.join('') === '토일') return '주말';
  return ordered.length ? ordered.join('·') + '요일' : '선택한 요일 없음';
}

function cronLabel(cron: string, eitherDay = false) {
  const parts = cron.trim().toLowerCase().split(/\s+/);
  if (parts.length !== 5) return '예약 시각';
  const [minute = '', hour = '', day = '', month = '', weekday = ''] = parts;
  const date = month === '*' ? [] : [month + '월'];
  let monthDay = day === '*' ? '' : day + '일';
  if (monthDay && !date.length && weekday === '*') monthDay = '매월 ' + monthDay;
  let weekDay = '';
  if (weekday === 'mon-fri') weekDay = '평일';
  else if (weekday !== '*') {
    const days = weekday.split(',');
    weekDay = days.every((token) => Object.hasOwn(weekdays, token))
      ? weekdayLabel(days)
      : weekday
          .replace(/[a-z]{3}/g, (token) => weekdays[token as keyof typeof weekdays] ?? token)
          .replace(/-/g, '~') + '요일';
  }
  if (monthDay && weekDay && eitherDay && !day.startsWith('*') && !weekday.startsWith('*'))
    date.push(`${monthDay} 또는 ${weekDay}`);
  else date.push(...[monthDay, weekDay].filter(Boolean));
  const numberList = /^\d+(,\d+)*$/;
  const wall = (value: string) => String(Number(value)).padStart(2, '0');
  const times =
    numberList.test(hour) && numberList.test(minute)
      ? hour
          .split(',')
          .flatMap((h) => minute.split(',').map((m) => wall(h) + ':' + wall(m)))
          .join(', ')
      : `${hour}시 ${minute}분`.replace('*시', '매시간').replace('*분', '매분').replace(/-/g, '~');
  return (date.join(' ') || '매일') + ' ' + times;
}

function recurring(values: Values) {
  const grouped = new Map<string, { day: string; message: string; times: string[] }>();
  for (const schedule of objects(values.schedules)) {
    const message = [schedule.title, schedule.body]
      .filter((s) => typeof s === 'string' && s)
      .join(' / ');
    const { cron, time } = schedule;
    const isCron = typeof cron === 'string' && !!cron;
    if (!isCron && (typeof time !== 'string' || !time)) continue;
    const day = isCron
      ? ''
      : Array.isArray(schedule.weekdays)
        ? weekdayLabel(schedule.weekdays)
        : '매일';
    const key = JSON.stringify([day, message, isCron]);
    const group = grouped.get(key) ?? { day, message, times: [] };
    group.times.push(isCron ? cronLabel(cron, true) : String(time));
    grouped.set(key, group);
  }
  return Array.from(grouped.values(), ({ day, message, times }) =>
    [day, times.join(', ') + (message ? '에' : ''), message].filter(Boolean).join(' '),
  ).join(' · ');
}

function recordReminder(
  values: Values,
  source: CollectionLabel | undefined,
  collections: CollectionLabels,
) {
  const fields = source ? [source] : [];
  const name = collectionName(source);
  const where = rulesText(values.where, fields, collections);
  const target =
    singleOp(values.where) === '='
      ? `${name}에서 ${where}인 것`
      : where
        ? `${name} · ${when(values.where, fields, collections)}`
        : name;
  const at = values.when_field ? field(values.when_field, fields) : '시간';
  const before =
    Array.isArray(values.before) && values.before.length
      ? values.before.join('·') + '분 전과 '
      : '';
  const timings = [`${before}${at}${particle(at, '가', '이')} 되면 알림`];
  const yearly = values.repeat === 'yearly';
  if (yearly) timings[0] = '매년 ' + timings[0];
  const until = values.until_field ? field(values.until_field, fields) : '완료';
  const escalation =
    values.escalation === undefined ? [30, 60, 180, '다음날 08:00'] : values.escalation;
  for (const shift of objects(values.shift_if)) {
    const condition = when(shift.when, fields, collections);
    const { to, minutes } = shift;
    const change = to
      ? `${to}에 알림`
      : typeof minutes === 'number' && Number.isInteger(minutes)
        ? minutes === 0
          ? '시각 유지'
          : `${Math.abs(minutes)}분 ${minutes < 0 ? '앞당김' : '미룸'}`
        : '';
    if (change) timings.push(`${condition} ${change}`);
  }
  if (!yearly && Array.isArray(escalation) && escalation.length) {
    const offsets = escalation.slice(0, -1).filter(Number.isInteger);
    const last: unknown = escalation.at(-1);
    const repeats = offsets.length ? [offsets.join('·') + '분 뒤'] : [];
    repeats.push(
      ...escalation
        .filter((value): value is string => typeof value === 'string')
        .map((value) => value.replace('다음날 ', '다음 날부터 매일 ')),
    );
    if (Number.isInteger(last)) repeats.push(`${last}분마다`);
    timings.push(`${until} 체크 전까지 ${repeats.join(', ')} 재알림`);
  } else if (!yearly || values.until_field) timings.push(`${until} 체크 전까지`);
  if (object(values.quiet_hours)) {
    const { start = '23:00', end = '07:30' } = values.quiet_hours;
    if (start !== end) timings.push(`${start}~${end} 알림 미룸`);
  }
  return [target, ...timings].join(' · ');
}

function extractSummary(source: CollectionLabel | undefined, action: string) {
  const fields = source?.fields.map((f) => f.label).join(', ');
  return `${action} → ${collectionName(source)}` + (fields ? `(${fields})` : '');
}

export function inputSummary(collection: unknown, collections: CollectionLabels) {
  return extractSummary(
    collections.find((c) => c.key === collection),
    '말로 기록하기',
  );
}

/** 서버 compose/cards.py와 같은 문장을 만든다. */
export function summary(
  step: CardStep,
  meta?: Ingredient,
  collections: CollectionLabels = [],
  recordSource?: unknown,
) {
  const values = step.config ?? {};
  const source = collections.find((c) => c.key === values.collection);
  if (step.block === 'active_period' && values.active_from && values.active_until)
    return `${values.yearly ? '매년 ' : ''}${values.active_from} ~ ${values.active_until}에만 실행`;
  if (
    step.block === 'threshold_alert' ||
    (step.block === 'digest_report' && values.summary_type === 'goal_remaining')
  ) {
    const period = periods.get(String(values.period ?? 'week')) ?? '기간';
    const metric = values.sum_field
      ? field(values.sum_field, source ? [source] : []) + ' 합계'
      : '기록 수';
    const title = `${collectionName(source)} ${period} ${metric}`;
    const label =
      step.block === 'threshold_alert'
        ? `${title} ${valueLabel(values.threshold)} ${values.comparison === 'above' ? '초과' : '미만'}이면 한 번 알림`
        : `${title} 목표 ${valueLabel(values.target)}까지 남은 양과 하루 권장량`;
    return step.trigger?.cron ? label + ' · ' + cronLabel(step.trigger.cron) : label;
  }
  switch (step.block) {
    case 'record_reminder':
      return recordReminder(values, source, collections);
    case 'recurring_reminder': {
      const label = recurring(values);
      if (label) return label;
      break;
    }
    case 'condition': {
      const fields = collections.find((c) => c.key === recordSource);
      return when(values, fields ? [fields] : collections, collections);
    }
    case 'llm_extract':
      return extractSummary(source, '입력에서 읽기');
    case 'digest_report': {
      const period = values.period === undefined ? 'week' : String(values.period);
      const aggregates = source?.summaries
        ?.filter((s) => s.period === period)
        .map((s) => (s.field ? `${field(s.field, [source])} ${aggregations[s.agg]}` : '기록 수'));
      return [
        `${collectionName(source)} ${periods.get(period) ?? '기간'} 요약`,
        aggregates?.join(', ') || '기록 수',
        ...(step.trigger?.cron ? [cronLabel(step.trigger.cron)] : []),
      ].join(' · ');
    }
  }
  for (const key of meta?.text_templates ?? []) {
    const text = values[key];
    if (typeof text === 'string' && text) {
      return text.replace(
        /\{([a-z][a-z0-9_]*)\}/g,
        (_, name) => '{' + field(name, source ? [source] : collections) + '}',
      );
    }
  }
  if (typeof values.title === 'string' && values.title) return values.title;
  return meta?.description || meta?.display_name || '알 수 없는 재료';
}

/** 원래 인덱스를 유지해서 묶음을 펼쳐도 개별 재료를 고칠 수 있다. */
export function groupIngredients(items: CardStep[]) {
  const groups: { index: number; items: CardStep[] }[] = [];
  for (let index = 0; index < items.length;) {
    const group = items.slice(index, index + inputPipeline.length);
    const bundled = inputPipeline.every(
      (block, offset) => group[offset]?.block === block && !group[offset]?.trigger,
    );
    groups.push({ index, items: bundled ? group : [items[index]!] });
    index += bundled ? group.length : 1;
  }
  return groups;
}
