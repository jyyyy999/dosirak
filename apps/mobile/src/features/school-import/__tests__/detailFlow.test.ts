import {
  DetailReader,
  detailTargets,
  MAX_DETAILS,
  withDetails,
  type DetailReaderHost,
} from '@/features/school-import/detailFlow';
import type { ImportDetail, ImportItem } from '@/features/school-import/types';

const MAIN = 'https://lms.suwings.syu.ac.kr/ilos/main/main_form.acl';
const ROOM = 'https://lms.suwings.syu.ac.kr/ilos/st/course/submain_form.acl';
const DETAIL = 'https://lms.suwings.syu.ac.kr/ilos/st/course/report_view_form.acl';

const task = (title: string, over: Partial<ImportItem> = {}): ImportItem => ({
  title,
  dueAt: '2026-12-10T23:59:00+09:00',
  allDay: false,
  kind: 'assignment',
  page: 0,
  linkIndex: 0,
  ...over,
});

const detail = (description: string, over: Partial<ImportDetail> = {}): ImportDetail => ({
  kind: 'report',
  fields: [{ label: '배점', value: '10' }],
  description,
  attachments: [],
  ...over,
});

describe('detailTargets', () => {
  it('처음 달의 과제 링크만, 최대 15개', () => {
    const items = [
      task('이번 달'),
      task('다음 달', { page: 1 }),
      task('링크 없음', { linkIndex: undefined }),
      { ...task('학사'), kind: 'academic' as const, linkIndex: undefined },
      task('이번 달 2', { linkIndex: 1 }),
    ];
    expect(detailTargets(items)).toEqual([0, 4]);
    const many = Array.from({ length: 20 }, (_, i) => task(`과제 ${i}`, { linkIndex: i }));
    expect(detailTargets(many)).toHaveLength(MAX_DETAILS);
  });
});

describe('withDetails', () => {
  it('상세를 붙이고, 제출 시각이 있으면 제출로 본다', () => {
    const items = [task('a', { status: '미제출' }), task('b', { status: '미제출' }), task('c')];
    const details = new Map([
      [0, detail('설명 a')],
      [1, detail('설명 b', { submittedAt: '2026-12-05T15:20:00+09:00' })],
    ]);
    const merged = withDetails(items, details);
    expect(merged[0]).toMatchObject({ status: '미제출', detail: { description: '설명 a' } });
    expect(merged[1]).toMatchObject({ status: '제출' });
    expect(merged[2]).toBe(items[2]);
  });
});

describe('DetailReader', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  function setup(targets: number[]) {
    const log: string[] = [];
    const done = jest.fn<void, [Map<number, ImportDetail>]>();
    const host: DetailReaderHost = {
      isReadyPage: (u) => u === MAIN,
      isDetailPage: (u) => u === DETAIL,
      listUrl: MAIN,
      goTo: (u) => log.push(`goto ${u === MAIN ? 'main' : u}`),
      inject: (code) => log.push(code),
      openScript: (i) => `open ${i}`,
      detailScript: (i) => `read ${i}`,
      onProgress: (current, total) => log.push(`progress ${current}/${total}`),
      onDone: done,
      timeoutMs: 20_000,
      settleMs: 5_000,
    };
    const reader = new DetailReader(targets, host);
    return { reader, log, done };
  }

  it('목록 → 링크 누르기 → (과목방) → 상세 읽기 → 다음 과제, 하나는 시간 초과로 건너뛴다', () => {
    const { reader, log, done } = setup([0, 2]);
    reader.start();
    expect(log).toEqual(['progress 1/2', 'goto main']);

    reader.loadEnd(MAIN);
    reader.loadEnd(ROOM); // 과목방을 거쳐 간다
    reader.loadEnd(DETAIL);
    expect(log.slice(2)).toEqual(['open 0', 'read 0']);
    reader.message(0, detail('첫 과제'));
    expect(log.slice(4)).toEqual(['progress 2/2', 'goto main']);

    reader.loadEnd(MAIN);
    expect(log.at(-1)).toBe('open 2');
    // 링크를 눌렀는데 아무 화면에도 도착하지 않는다 → 20초 뒤 상세 없이 넘어간다.
    jest.advanceTimersByTime(20_000);
    expect(done).toHaveBeenCalledTimes(1);
    expect([...done.mock.calls[0]![0].entries()]).toEqual([[0, detail('첫 과제')]]);
    expect(log.at(-1)).toBe('goto main'); // 끝나면 목록으로 돌아가 둔다
    expect(reader.done).toBe(true);
  });

  it('상세가 아닌 화면에서 더 움직이지 않으면 잠시 뒤 상세 없이 넘어간다', () => {
    const { reader, done } = setup([1]);
    reader.start();
    reader.loadEnd(MAIN);
    reader.loadEnd(ROOM);
    jest.advanceTimersByTime(4_999);
    expect(done).not.toHaveBeenCalled();
    jest.advanceTimersByTime(1);
    expect(done).toHaveBeenCalledWith(new Map());
  });

  it('늦게 온 다른 항목의 결과와 끝난 뒤 이벤트는 무시한다', () => {
    const { reader, log, done } = setup([0, 1]);
    reader.start();
    reader.loadEnd(MAIN);
    reader.message(5, detail('엉뚱한 항목'));
    expect(log.at(-1)).toBe('open 0');
    reader.message(0, null); // 링크를 못 눌렀다
    reader.loadEnd(MAIN);
    reader.loadEnd(DETAIL);
    reader.message(1, detail('둘째'));
    expect([...done.mock.calls[0]![0].keys()]).toEqual([1]);
    const before = log.length;
    reader.loadEnd(MAIN);
    reader.message(1, detail('다시'));
    jest.advanceTimersByTime(60_000);
    expect(log).toHaveLength(before);
    expect(done).toHaveBeenCalledTimes(1);
  });

  it('메인이 다시 열리면 링크를 또 누르지 않는다(반복 접속 방지)', () => {
    const { reader, log } = setup([0]);
    reader.start();
    reader.loadEnd(MAIN);
    reader.loadEnd(MAIN);
    expect(log.filter((l) => l.startsWith('open'))).toHaveLength(1);
  });

  it('건너뛰기는 읽은 데까지만 쓰고 끝낸다', () => {
    const { reader, done } = setup([0, 1, 2]);
    reader.start();
    reader.loadEnd(MAIN);
    reader.loadEnd(DETAIL);
    reader.message(0, detail('하나'));
    reader.skip();
    expect([...done.mock.calls[0]![0].keys()]).toEqual([0]);
    reader.skip();
    expect(done).toHaveBeenCalledTimes(1);
  });

  it('읽을 과제가 없으면 바로 끝낸다', () => {
    const { reader, log, done } = setup([]);
    reader.start();
    expect(done).toHaveBeenCalledWith(new Map());
    expect(log).toEqual([]);
  });
});
