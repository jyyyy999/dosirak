import type { AgentConfig } from '@/features/types';

import {
  applyMappingToConfig,
  describeMapping,
  eligibleFields,
  mappingEditMessage,
  mappingForCollection,
  mappingsFromConfig,
  mappingToConfig,
  parseMapping,
  proposalMatchesMapping,
  rolesForTarget,
  suggestMapping,
  supportedTargets,
  validateMapping,
} from '../mapping';
import { CAL_MAPPING, REM_MAPPING, TASKS } from '../testFixtures';

function config(outputs: AgentConfig['outputs']): AgentConfig {
  return {
    name: '할 일',
    triggers: [{ type: 'manual_input', accepts: ['text'] }],
    steps: [{ block: 'text_input', config: {} }],
    outputs,
    collections: [TASKS],
  } as AgentConfig;
}

const DIGEST = { block: 'digest_report', config: { collection: 'tasks' }, trigger: null };

describe('eligibleFields', () => {
  it('칸마다 맞는 타입의 보이는 필드만 고른다', () => {
    expect(eligibleFields(TASKS, 'start_field').map((f) => f.key)).toEqual([
      'due',
      'day',
      'until',
      'last_day',
    ]);
    expect(eligibleFields(TASKS, 'done_field').map((f) => f.key)).toEqual(['done']);
    // B1a 계산(computed) 필드도 제목·메모로 쓸 수 있다. 날짜 칸에는 못 쓴다.
    expect(eligibleFields(TASKS, 'title_field').map((f) => f.key)).toEqual([
      'title',
      'memo',
      'tags',
      'left_min',
    ]);
    expect(eligibleFields(TASKS, 'notes_field').map((f) => f.key)).toContain('left_min');
  });

  it('대상마다 쓰는 칸이 다르다(종료는 일정, 완료는 미리알림)', () => {
    expect(rolesForTarget('calendar')).toContain('end_field');
    expect(rolesForTarget('calendar')).not.toContain('done_field');
    expect(rolesForTarget('reminders')).toContain('done_field');
    expect(rolesForTarget('reminders')).not.toContain('end_field');
  });
});

describe('supportedTargets', () => {
  it('iOS는 캘린더·미리알림, 안드로이드는 캘린더만, 웹은 없음', () => {
    expect(supportedTargets('ios')).toEqual(['calendar', 'reminders']);
    expect(supportedTargets('android')).toEqual(['calendar']);
    expect(supportedTargets('web')).toEqual([]);
  });
});

describe('parseMapping / mappingsFromConfig', () => {
  it('target이 없으면 캘린더, 잘못된 모양은 버린다', () => {
    expect(parseMapping({ collection: 'tasks', title_field: 'title', start_field: 'due' })).toEqual(
      {
        collection: 'tasks',
        target: 'calendar',
        title_field: 'title',
        start_field: 'due',
        end_field: null,
        done_field: null,
        notes_field: null,
      },
    );
    expect(parseMapping({ collection: 'tasks', title_field: 'title' })).toBeNull();
    expect(parseMapping({ ...CAL_MAPPING, target: 'email' })).toBeNull();
    expect(parseMapping('x')).toBeNull();
  });

  it('device_export 출력만 읽고 같은 컬렉션·대상 중복은 처음 것만 쓴다', () => {
    const c = config([
      DIGEST,
      { block: 'device_export', config: CAL_MAPPING },
      { block: 'device_export', config: { ...CAL_MAPPING, title_field: 'memo' } },
      { block: 'device_export', config: { ...REM_MAPPING, collection: 'other' } },
    ]);
    const mappings = mappingsFromConfig(c);
    expect(mappings).toHaveLength(2);
    expect(mappings[0]?.title_field).toBe('title');
    expect(mappingForCollection(c, 'other')?.target).toBe('reminders');
    expect(mappingForCollection(c, 'none')).toBeNull();
    expect(mappingsFromConfig(null)).toEqual([]);
  });
});

describe('validateMapping', () => {
  it('맞는 매핑은 오류가 없다', () => {
    expect(validateMapping(CAL_MAPPING, TASKS, 'android')).toEqual([]);
    expect(validateMapping(REM_MAPPING, TASKS, 'ios')).toEqual([]);
  });

  it('안드로이드 미리알림, 없는 필드, 숨긴 필드, 타입이 틀린 필드를 알려준다', () => {
    expect(validateMapping(REM_MAPPING, TASKS, 'android')[0]).toContain('안드로이드');
    const errors = validateMapping(
      { ...CAL_MAPPING, title_field: 'nope', start_field: 'old_due', end_field: 'memo' },
      TASKS,
      'ios',
    );
    expect(errors).toEqual([
      "제목 필드 'nope'가 컬렉션에 없어요.",
      "시작 필드 '옛 마감'는 숨긴 필드예요.",
      "종료 칸에는 '메모' 필드를 쓸 수 없어요.",
    ]);
    expect(validateMapping({ ...REM_MAPPING, done_field: 'memo' }, TASKS, 'ios')).toEqual([
      "완료 칸에는 '메모' 필드를 쓸 수 없어요.",
    ]);
  });
});

describe('suggestMapping', () => {
  it('제목은 primary_field, 시작은 datetime 우선. iOS에 bool이 있으면 미리알림', () => {
    expect(suggestMapping(TASKS, 'tasks', 'ios')).toMatchObject({
      target: 'reminders',
      title_field: 'title',
      start_field: 'due',
      done_field: 'done',
    });
    expect(suggestMapping(TASKS, 'tasks', 'android')).toMatchObject({
      target: 'calendar',
      done_field: null,
    });
  });

  it('날짜 필드가 없으면 null', () => {
    const noDates = { ...TASKS, fields: TASKS.fields.filter((f) => !f.type.startsWith('date')) };
    expect(suggestMapping(noDates, 'tasks', 'ios')).toBeNull();
  });
});

describe('mappingToConfig / applyMappingToConfig', () => {
  it('대상에서 안 쓰는 칸과 빈 칸은 저장하지 않는다', () => {
    expect(mappingToConfig({ ...CAL_MAPPING, done_field: 'done' })).toEqual({
      collection: 'tasks',
      target: 'calendar',
      title_field: 'title',
      start_field: 'due',
      end_field: 'until',
      notes_field: 'memo',
    });
  });

  it('있으면 그 자리에서 바꾸고, 없으면 끝에 추가하고, null이면 지운다', () => {
    const base = config([{ block: 'device_export', config: CAL_MAPPING }, DIGEST]);
    const replaced = applyMappingToConfig(base, 'tasks', REM_MAPPING);
    expect(replaced.outputs?.map((o) => o.block)).toEqual(['device_export', 'digest_report']);
    expect(replaced.outputs?.[0]?.config).toEqual(mappingToConfig(REM_MAPPING));

    const added = applyMappingToConfig(config([DIGEST]), 'tasks', CAL_MAPPING);
    expect(added.outputs?.map((o) => o.block)).toEqual(['digest_report', 'device_export']);

    expect(applyMappingToConfig(base, 'tasks', null).outputs).toEqual([DIGEST]);
  });
});

describe('proposalMatchesMapping', () => {
  const current = config([DIGEST]);

  it('요청한 매핑만 추가된 수정안이면 true(서버가 채운 null 기본값은 무시)', () => {
    const proposed = config([
      DIGEST,
      {
        block: 'device_export',
        config: { ...mappingToConfig(CAL_MAPPING), done_field: null },
        trigger: null,
      },
    ]);
    expect(proposalMatchesMapping(current, proposed, 'tasks', CAL_MAPPING)).toBe(true);
  });

  it('매핑 값이 다르거나 다른 설정까지 바뀌면 false', () => {
    const wrongField = config([
      DIGEST,
      { block: 'device_export', config: { ...mappingToConfig(CAL_MAPPING), title_field: 'memo' } },
    ]);
    expect(proposalMatchesMapping(current, wrongField, 'tasks', CAL_MAPPING)).toBe(false);

    const extraChange = {
      ...config([DIGEST, { block: 'device_export', config: mappingToConfig(CAL_MAPPING) }]),
      name: '다른 이름',
    };
    expect(proposalMatchesMapping(current, extraChange, 'tasks', CAL_MAPPING)).toBe(false);
  });

  it('끄기 요청은 이 컬렉션의 device_export가 없어야 true', () => {
    const withMapping = config([DIGEST, { block: 'device_export', config: CAL_MAPPING }]);
    expect(proposalMatchesMapping(withMapping, config([DIGEST]), 'tasks', null)).toBe(true);
    expect(proposalMatchesMapping(withMapping, withMapping, 'tasks', null)).toBe(false);
  });
});

describe('문구', () => {
  it('편집기 요청문에 컬렉션 key와 정확한 config JSON이 들어간다', () => {
    const message = mappingEditMessage('할 일', 'tasks', REM_MAPPING);
    expect(message).toContain('config.collection이 "tasks"');
    expect(message).toContain(JSON.stringify(mappingToConfig(REM_MAPPING)));
    expect(mappingEditMessage('할 일', 'tasks', null)).toContain('삭제해줘');
  });

  it('한 줄 요약은 필드 라벨로 보여준다(미리알림의 시작은 마감)', () => {
    expect(describeMapping(CAL_MAPPING, TASKS)).toBe(
      '캘린더 · 제목 제목 · 시작 마감 · 종료 끝 · 메모 메모',
    );
    expect(describeMapping(REM_MAPPING, TASKS)).toBe(
      '미리알림 · 제목 제목 · 마감 마감 · 완료 완료 · 메모 메모',
    );
  });
});
