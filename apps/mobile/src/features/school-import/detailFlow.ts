/**
 * 과제 상세 읽기 순서(X2). 웹뷰 이벤트를 받아 다음에 할 일을 정한다(화면과 떨어진 순수 로직).
 *
 * 과제마다: 목록 화면으로 가기 → 도착하면 과제 링크 누르기 → (과목방을 거쳐) 상세 화면에 도착하면
 * 읽기 → 결과를 받으면 다음 과제. 한 과제가 시간 안에 끝나지 않으면 상세 없이 넘어간다.
 * 사용자가 누른 이번 가져오기에서 과제 수(최대 15개)만큼만 열고, 다시 반복해서 접속하지 않는다.
 */
import type { ImportDetail, ImportItem } from './types';

/** 한 번에 상세를 읽을 최대 과제 수 */
export const MAX_DETAILS = 15;
/** 한 과제(목록 → 상세 → 읽기)에 주는 시간 */
export const DETAIL_TIMEOUT_MS = 20_000;
/** 상세 화면이 아닌 곳에 도착한 뒤 더 움직이지 않으면 상세 없음으로 보는 시간 */
export const DETAIL_SETTLE_MS = 5_000;

/**
 * 상세를 읽을 항목 번호. 처음 화면의 달(page 0)에 있는 과제만 읽는다:
 * 다음 달 목록의 과제는 다음 달로 넘겨야 누를 수 있어서 목록 정보만 저장한다.
 */
export function detailTargets(items: ImportItem[], max: number = MAX_DETAILS): number[] {
  const targets: number[] = [];
  items.forEach((item, index) => {
    if (item.kind === 'assignment' && item.page === 0 && item.linkIndex !== undefined) {
      targets.push(index);
    }
  });
  return targets.slice(0, max);
}

/** 읽은 상세를 항목에 붙인다. 제출 시각이 있으면 '제출'로 본다. */
export function withDetails(items: ImportItem[], details: Map<number, ImportDetail>): ImportItem[] {
  return items.map((item, index) => {
    const detail = details.get(index);
    if (!detail) return item;
    return detail.submittedAt ? { ...item, detail, status: '제출' } : { ...item, detail };
  });
}

export type DetailReaderHost = {
  isReadyPage(url: string): boolean;
  isDetailPage(url: string): boolean;
  /** 목록 화면 주소(어댑터의 backToList) */
  listUrl: string;
  /** 웹뷰를 이 주소로 보낸다 */
  goTo(url: string): void;
  inject(script: string): void;
  /** 항목 번호 → 목록에서 링크를 누르는 스크립트(못 만들면 null) */
  openScript(index: number): string | null;
  /** 항목 번호 → 상세 화면을 읽는 스크립트(못 만들면 null) */
  detailScript(index: number): string | null;
  /** current: 지금 읽는 과제 순번(1부터) */
  onProgress(current: number, total: number): void;
  onDone(details: Map<number, ImportDetail>): void;
  timeoutMs?: number;
  settleMs?: number;
};

type Step = 'to-list' | 'opened' | 'reading';

export class DetailReader {
  private pos = 0;
  private step: Step = 'to-list';
  private finished = false;
  private readonly details = new Map<number, ImportDetail>();
  private itemTimer: ReturnType<typeof setTimeout> | null = null;
  private settleTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(
    private readonly targets: number[],
    private readonly host: DetailReaderHost,
  ) {}

  get done(): boolean {
    return this.finished;
  }

  /** 지금 읽는 항목 번호 */
  get current(): number | undefined {
    return this.finished ? undefined : this.targets[this.pos];
  }

  start(): void {
    if (this.targets.length === 0) {
      this.finish();
      return;
    }
    this.begin();
  }

  /** 웹뷰가 페이지를 다 불러왔을 때 */
  loadEnd(url: string): void {
    if (this.finished) return;
    this.clearSettle();
    const index = this.targets[this.pos]!;
    if (this.step === 'to-list' && this.host.isReadyPage(url)) {
      const script = this.host.openScript(index);
      if (!script) return this.next();
      this.step = 'opened';
      this.host.inject(script);
      return;
    }
    if (this.step !== 'reading' && this.host.isDetailPage(url)) {
      const script = this.host.detailScript(index);
      if (!script) return this.next();
      this.step = 'reading';
      this.host.inject(script);
      return;
    }
    if (this.step === 'opened') {
      // 과목방처럼 거쳐 가는 화면이거나 상세가 없는 화면. 더 움직이지 않으면 상세 없이 넘어간다.
      this.settleTimer = setTimeout(() => this.next(), this.host.settleMs ?? DETAIL_SETTLE_MS);
    }
  }

  /** 웹뷰가 보낸 상세 결과. 지금 읽는 항목이 아니면 무시한다(늦게 온 메시지). */
  message(index: number, detail: ImportDetail | null): void {
    if (this.finished || index !== this.targets[this.pos]) return;
    if (detail) this.details.set(index, detail);
    this.next();
  }

  /** 사용자가 "건너뛰기"를 눌렀을 때: 읽은 데까지만 쓴다. */
  skip(): void {
    if (!this.finished) this.finish();
  }

  /** 화면을 떠날 때 */
  dispose(): void {
    this.finished = true;
    this.clearTimers();
  }

  private begin(): void {
    this.step = 'to-list';
    this.clearTimers();
    this.host.onProgress(this.pos + 1, this.targets.length);
    this.itemTimer = setTimeout(() => this.next(), this.host.timeoutMs ?? DETAIL_TIMEOUT_MS);
    this.host.goTo(this.host.listUrl);
  }

  private next(): void {
    if (this.finished) return;
    this.pos += 1;
    if (this.pos >= this.targets.length) this.finish();
    else this.begin();
  }

  private finish(): void {
    this.finished = true;
    this.clearTimers();
    // 상세 화면에 남지 않도록 목록으로 돌려 둔다(다시 읽기를 누르면 바로 읽을 수 있게).
    if (this.targets.length > 0) this.host.goTo(this.host.listUrl);
    this.host.onDone(new Map(this.details));
  }

  private clearSettle(): void {
    if (this.settleTimer) clearTimeout(this.settleTimer);
    this.settleTimer = null;
  }

  private clearTimers(): void {
    this.clearSettle();
    if (this.itemTimer) clearTimeout(this.itemTimer);
    this.itemTimer = null;
  }
}
