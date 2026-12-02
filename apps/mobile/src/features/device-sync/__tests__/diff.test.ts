import { draftHash, recordToDraft } from '../draft';
import { linkAfter, planDeviceSync, planRemoveAll, RECENT_WINDOW_DAYS } from '../diff';
import { REM_MAPPING, record, resolved } from '../testFixtures';
import type { DeviceItemState, DeviceLink, DevicePlanInput, LinkMap } from '../types';

const NOW = new Date('2026-12-02T03:00:00Z');
const DUE = '2026-12-10T10:00:00Z';

function plan(overrides: Partial<DevicePlanInput>) {
  return planDeviceSync({
    records: [],
    complete: true,
    mapping: resolved(),
    links: {},
    device: {},
    now: NOW,
    ...overrides,
  });
}

function linkFor(
  r: ReturnType<typeof record>,
  deviceId: string | null,
  mapping = resolved(),
): DeviceLink {
  const draft = recordToDraft(r, mapping)!;
  return { deviceId, hash: draftHash(draft), done: draft.completed };
}

describe('planDeviceSync: 서버 → 기기', () => {
  it('연결이 없는 기록은 만든다', () => {
    const r = record(1, { title: '치과', due: DUE });
    const ops = plan({ records: [r] });
    expect(ops).toEqual([{ type: 'create', recordId: 1, draft: recordToDraft(r, resolved()) }]);
  });

  it('이미 연결돼 있고 내용이 같으면 아무것도 안 한다(중복 방지)', () => {
    const r = record(1, { title: '치과', due: DUE });
    const ops = plan({
      records: [r, r],
      links: { 1: linkFor(r, 'ev1') },
      device: { ev1: { exists: true } },
    });
    expect(ops).toEqual([]);
  });

  it('내용이 바뀌면 고친다', () => {
    const before = record(1, { title: '치과', due: DUE });
    const after = record(1, { title: '치과 (변경)', due: DUE });
    const ops = plan({
      records: [after],
      links: { 1: linkFor(before, 'ev1') },
      device: { ev1: { exists: true } },
    });
    expect(ops).toEqual([
      { type: 'update', recordId: 1, deviceId: 'ev1', draft: recordToDraft(after, resolved()) },
    ]);
  });

  it('기록이 지워지면 기기 항목도 지운다. 받은 기록이 불완전하면 지우지 않는다', () => {
    const r = record(1, { title: '치과', due: DUE });
    const links: LinkMap = { 1: linkFor(r, 'ev1'), 2: { deviceId: null, hash: 'x', done: null } };
    expect(plan({ records: [], links })).toEqual([
      { type: 'remove', recordId: 1, deviceId: 'ev1' },
      { type: 'forget', recordId: 2 },
    ]);
    expect(plan({ records: [], links, complete: false })).toEqual([]);
  });

  it('시작 값이 사라지면 기기 항목을 지운다', () => {
    const before = record(1, { title: '치과', due: DUE });
    const after = record(1, { title: '치과' });
    expect(
      plan({
        records: [after],
        links: { 1: linkFor(before, 'ev1') },
        device: { ev1: { exists: true } },
      }),
    ).toEqual([{ type: 'remove', recordId: 1, deviceId: 'ev1' }]);
  });

  it(`${RECENT_WINDOW_DAYS}일보다 오래된 기록은 새로 만들지 않는다`, () => {
    const old = record(1, { title: '옛 일정', due: '2026-10-01T00:00:00Z' });
    expect(plan({ records: [old] })).toEqual([]);
  });
});

describe('planDeviceSync: 기기에서 지운 항목', () => {
  it('기기에서 지웠고 기록이 그대로면 표시만 하고 다시 만들지 않는다', () => {
    const r = record(1, { title: '치과', due: DUE });
    const link = linkFor(r, 'ev1');
    const first = plan({ records: [r], links: { 1: link }, device: { ev1: { exists: false } } });
    expect(first).toEqual([{ type: 'tombstone', recordId: 1, hash: link.hash }]);

    const tomb = linkAfter(first[0]!)!;
    expect(tomb.deviceId).toBeNull();
    expect(plan({ records: [r], links: { 1: tomb } })).toEqual([]);
  });

  it('지운 뒤 기록이 바뀌면 다시 만든다', () => {
    const before = record(1, { title: '치과', due: DUE });
    const after = record(1, { title: '치과 다시', due: DUE });
    const tomb: DeviceLink = { ...linkFor(before, null) };
    expect(plan({ records: [after], links: { 1: tomb } })[0]?.type).toBe('create');
    expect(
      plan({ records: [after], links: { 1: linkFor(before, 'ev1') }, device: {} })[0]?.type,
    ).toBe('create');
  });
});

describe('planDeviceSync: 미리알림 완료 반영(기기 → 서버)', () => {
  const mapping = resolved(REM_MAPPING);
  const open = record(1, { title: '보고서', due: DUE, done: false });

  function run(r: ReturnType<typeof record>, link: DeviceLink, state: DeviceItemState) {
    return plan({ mapping, records: [r], links: { 1: link }, device: { rem1: state } });
  }

  it('기기에서 완료하면 서버 done_field를 true로', () => {
    const ops = run(open, linkFor(open, 'rem1', mapping), { exists: true, completed: true });
    expect(ops).toEqual([
      {
        type: 'pushDone',
        recordId: 1,
        deviceId: 'rem1',
        done: true,
        draft: { ...recordToDraft(open, mapping)!, completed: true },
        updateDevice: false,
      },
    ]);
    // 반영 뒤 연결은 완료 상태로 맞춰져 다음 동기화에서는 할 일이 없다.
    const next = linkAfter(ops[0]!)!;
    const done = record(1, { title: '보고서', due: DUE, done: true });
    expect(run(done, next, { exists: true, completed: true })).toEqual([]);
  });

  it('기기에서 완료를 취소해도 반영한다', () => {
    const done = record(1, { title: '보고서', due: DUE, done: true });
    const ops = run(done, linkFor(done, 'rem1', mapping), { exists: true, completed: false });
    expect(ops[0]).toMatchObject({ type: 'pushDone', done: false });
  });

  it('완료와 함께 서버 내용도 바뀌었으면 기기 항목도 고친다', () => {
    const renamed = record(1, { title: '보고서 v2', due: DUE, done: false });
    const ops = run(renamed, linkFor(open, 'rem1', mapping), { exists: true, completed: true });
    expect(ops[0]).toMatchObject({ type: 'pushDone', done: true, updateDevice: true });
  });

  it('서버에서 완료로 바뀌면 기기 항목을 완료로 고친다', () => {
    const done = record(1, { title: '보고서', due: DUE, done: true });
    const ops = run(done, linkFor(open, 'rem1', mapping), { exists: true, completed: false });
    expect(ops).toEqual([
      { type: 'update', recordId: 1, deviceId: 'rem1', draft: recordToDraft(done, mapping) },
    ]);
  });

  it('done_field가 없으면 기기 완료 상태를 건드리지 않는다', () => {
    const noDone = resolved({ ...REM_MAPPING, done_field: null });
    const r = record(1, { title: '보고서', due: DUE });
    const ops = plan({
      mapping: noDone,
      records: [r],
      links: { 1: linkFor(r, 'rem1', noDone) },
      device: { rem1: { exists: true, completed: true } },
    });
    expect(ops).toEqual([]);
  });
});

describe('linkAfter / planRemoveAll', () => {
  it('만들기는 새 기기 id로 연결, 지우기는 연결 삭제', () => {
    const r = record(1, { title: '치과', due: DUE });
    const draft = recordToDraft(r, resolved())!;
    expect(linkAfter({ type: 'create', recordId: 1, draft }, 'ev9')).toEqual({
      deviceId: 'ev9',
      hash: draftHash(draft),
      done: null,
    });
    expect(linkAfter({ type: 'remove', recordId: 1, deviceId: 'ev9' })).toBeNull();
    expect(linkAfter({ type: 'forget', recordId: 1 })).toBeNull();
  });

  it('매핑이 빠지면 연결된 기기 항목을 모두 지운다', () => {
    expect(
      planRemoveAll({
        1: { deviceId: 'ev1', hash: 'a', done: null },
        2: { deviceId: null, hash: 'b', done: null },
      }),
    ).toEqual([
      { type: 'remove', recordId: 1, deviceId: 'ev1' },
      { type: 'forget', recordId: 2 },
    ]);
  });
});
