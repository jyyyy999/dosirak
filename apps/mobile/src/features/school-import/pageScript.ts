/* eslint-disable no-var -- 웹뷰에 주입하는 함수는 바벨이 바꾸지 않도록 var만 쓴다(types.ts 참고). */
/**
 * 웹뷰에 주입할 읽기 스크립트를 만든다.
 *
 * 어댑터의 extract·createPageControls와 아래 runPageImport의 소스를 그대로 이어 붙인다.
 * Jest는 같은 함수를 직접 부르고, 웹뷰는 그 소스를 실행하므로 두 곳이 같은 코드를 쓴다.
 * 스크립트는 화면에 보이는 일정 목록만 읽고, 쿠키·폼 값은 읽지 않는다.
 */
import type {
  DetailMessage,
  ExtractResult,
  ImportDetail,
  ImportItem,
  PageControls,
  PageMessage,
  SchoolAdapter,
} from './types';

export type RunOptions = {
  /** 읽을 페이지(달) 수 */
  pages: number;
  /** 화면이 바뀌기를 기다리는 최대 시간 */
  timeoutMs?: number;
  intervalMs?: number;
};

/**
 * 페이지 안에서 실행된다: 일정 영역을 기다리고 → 목록 보기로 바꾸고 → 읽고 →
 * 다음 달 컨트롤을 눌러 목록이 바뀌면 다시 읽는다. 결과는 post로 한 번만 보낸다.
 * 작성 규칙은 types.ts의 SchoolAdapter 주석과 같다(자기 완결, 'show source').
 */
export function runPageImport(
  doc: Document,
  extract: (doc: ParentNode) => ExtractResult,
  page: PageControls,
  post: (message: PageMessage) => void,
  options: RunOptions,
): void {
  'show source';
  var timeout = options.timeoutMs || 8000;
  var interval = options.intervalMs || 200;
  var items: ExtractResult['items'] = [];
  var seen: Record<string, boolean> = {};
  var skipped = 0;
  var pages = 0;
  var done = false;

  function send(message: PageMessage): void {
    if (done) return;
    done = true;
    post(message);
  }
  function check(fn: () => boolean): boolean {
    try {
      return fn();
    } catch {
      return false;
    }
  }
  function waitFor(cond: () => boolean, then: (ok: boolean) => void): void {
    var started = Date.now();
    function tick(): void {
      if (check(cond))
        return guard(function () {
          then(true);
        });
      if (Date.now() - started >= timeout)
        return guard(function () {
          then(false);
        });
      setTimeout(tick, interval);
    }
    tick();
  }
  function guard(fn: () => void): void {
    try {
      fn();
    } catch {
      send({ type: 'error', reason: 'exception' });
    }
  }
  function collect(): void {
    var result = extract(doc);
    skipped += result.skipped;
    for (var i = 0; i < result.items.length; i++) {
      var it = result.items[i]!;
      var key = [it.kind, it.courseName || '', it.title, it.dueAt].join('|');
      if (seen[key]) continue;
      seen[key] = true;
      it.page = pages;
      items.push(it);
    }
    pages += 1;
  }
  function finish(): void {
    var debug = '';
    try {
      debug = page.describe(doc);
    } catch {
      debug = 'describe-failed';
    }
    send({ type: 'result', items: items, skipped: skipped, pages: pages, debug: debug });
  }
  function readFrom(remaining: number): void {
    collect();
    if (remaining <= 1) return finish();
    var before = page.signature(doc);
    // 다음 달 컨트롤이 없거나 목록이 바뀌지 않으면 읽은 데까지만 보낸다.
    if (!page.goNext(doc)) return finish();
    waitFor(
      function () {
        return page.signature(doc) !== before;
      },
      function (changed) {
        if (!changed) return finish();
        // 목록이 바뀐 뒤에도 내용이 다 들어올 때까지 기다린다(못 들어와도 있는 만큼 읽는다).
        waitFor(
          function () {
            return page.isLoaded(doc);
          },
          function () {
            readFrom(remaining - 1);
          },
        );
      },
    );
  }

  guard(function () {
    waitFor(
      function () {
        return page.hasSchedule(doc);
      },
      function (ready) {
        if (!ready) return send({ type: 'not-ready' });
        if (!page.isListShown(doc)) page.showList(doc);
        waitFor(
          function () {
            return page.isListShown(doc);
          },
          function (shown) {
            if (!shown) return send({ type: 'error', reason: 'list-not-found' });
            // 목록 틀은 먼저 그려지고 일정은 나중에 불러오는 화면이 있어, 내용이 들어올 때까지 기다린다.
            waitFor(
              function () {
                return page.isLoaded(doc);
              },
              function () {
                readFrom(options.pages);
              },
            );
          },
        );
      },
    );
  });
}

export type OpenOptions = {
  /** 미리보기 항목 번호(결과 메시지에 그대로 돌려준다) */
  index: number;
  item: ImportItem;
  timeoutMs?: number;
  intervalMs?: number;
};

/**
 * 메인 화면에서 실행된다: 일정 목록이 다 뜨기를 기다렸다가 linkIndex번째 과제 링크를 누른다.
 * 누르면 페이지가 바뀌므로 아무것도 보내지 않고, 못 누르면 detail: null을 보낸다.
 */
export function runOpenItem(
  doc: Document,
  page: PageControls,
  post: (message: DetailMessage) => void,
  options: OpenOptions,
  extract: SchoolAdapter['extract'],
): void {
  'show source';
  var timeout = options.timeoutMs || 20000;
  var interval = options.intervalMs || 200;
  var started = Date.now();
  var shown = false;
  function fail(): void {
    post({ type: 'detail', index: options.index, detail: null });
  }
  function ready(): boolean {
    try {
      if (!page.hasSchedule(doc)) return false;
      if (!page.isListShown(doc)) {
        if (!shown) shown = page.showList(doc);
        return false;
      }
      return page.isLoaded(doc);
    } catch {
      return false;
    }
  }
  function tick(): void {
    if (ready()) {
      var opened = false;
      try {
        var target = options.item;
        var rows = extract(doc).items;
        for (var i = 0; i < rows.length; i++) {
          var row = rows[i]!;
          if (
            row.linkIndex !== undefined &&
            row.linkIndex === target.linkIndex &&
            row.title === target.title &&
            row.courseName === target.courseName &&
            row.section === target.section &&
            row.dueAt === target.dueAt
          ) {
            opened = page.openItem(doc, row.linkIndex);
            break;
          }
        }
      } catch {
        opened = false;
      }
      if (!opened) fail();
      return;
    }
    if (Date.now() - started >= timeout) return fail();
    setTimeout(tick, interval);
  }
  tick();
}

export type DetailReadOptions = { index: number; timeoutMs?: number; intervalMs?: number };

/** 상세 화면에서 실행된다: 내용 표가 뜰 때까지 기다렸다가 읽어 한 번 보낸다. */
export function runDetailRead(
  doc: Document,
  extractDetail: (doc: ParentNode, path: string) => ImportDetail | null,
  post: (message: DetailMessage) => void,
  options: DetailReadOptions,
): void {
  'show source';
  var timeout = options.timeoutMs || 20000;
  var interval = options.intervalMs || 200;
  var started = Date.now();
  var path = (doc.location && doc.location.pathname) || '';
  function tick(): void {
    var detail: ImportDetail | null = null;
    try {
      detail = extractDetail(doc, path);
    } catch {
      detail = null;
    }
    if (detail || Date.now() - started >= timeout) {
      post({ type: 'detail', index: options.index, detail: detail });
      return;
    }
    setTimeout(tick, interval);
  }
  tick();
}

/** 함수 소스. Hermes 바이트코드처럼 소스가 없으면 null. */
export function functionSource(fn: Function): string | null {
  const source = Function.prototype.toString.call(fn);
  if (!source || /\[(bytecode|native code)\]/.test(source) || !source.includes('show source')) {
    return null;
  }
  return source;
}

/** 웹뷰 injectJavaScript에 넘길 스크립트. 소스를 못 꺼내면 null(→ 스크린샷 대체 안내). */
export function buildInjectedScript(
  adapter: SchoolAdapter,
  options?: Partial<RunOptions>,
): string | null {
  const run = functionSource(runPageImport);
  const extract = functionSource(adapter.extract);
  const controls = functionSource(adapter.createPageControls);
  if (!run || !extract || !controls) return null;
  const runOptions: RunOptions = { pages: adapter.pageCount, ...options };
  return `(function () {
  function post(message) {
    window.ReactNativeWebView.postMessage(JSON.stringify(message));
  }
  try {
    var run = (${run});
    var extract = (${extract});
    var controls = (${controls})();
    run(document, extract, controls, post, ${JSON.stringify(runOptions)});
  } catch (e) {
    post({ type: 'error', reason: 'exception' });
  }
})();
true;`;
}

function wrap(body: string): string {
  return `(function () {
  function post(message) {
    window.ReactNativeWebView.postMessage(JSON.stringify(message));
  }
${body}
})();
true;`;
}

/** 메인 화면에서 과제 링크를 누르는 스크립트. 소스를 못 꺼내면 null(→ 상세 없이 넘어간다). */
export function buildOpenItemScript(adapter: SchoolAdapter, options: OpenOptions): string | null {
  const run = functionSource(runOpenItem);
  const controls = functionSource(adapter.createPageControls);
  const extract = functionSource(adapter.extract);
  if (!run || !controls || !extract) return null;
  return wrap(`  if (location.origin + location.pathname !== ${JSON.stringify(adapter.startUrl)}) return;
  try {
    var run = (${run});
    var controls = (${controls})();
    run(document, controls, post, ${JSON.stringify(options)}, (${extract}));
  } catch (e) {
    post({ type: 'detail', index: ${JSON.stringify(options.index)}, detail: null });
  }`);
}

/** 상세 화면을 읽는 스크립트. 소스를 못 꺼내면 null. */
export function buildDetailScript(
  adapter: SchoolAdapter,
  options: DetailReadOptions,
): string | null {
  const run = functionSource(runDetailRead);
  const extract = functionSource(adapter.extractDetail);
  if (!run || !extract) return null;
  return wrap(`  if (location.origin !== ${JSON.stringify(new URL(adapter.startUrl).origin)}) return;
  try {
    var run = (${run});
    var extract = (${extract});
    run(document, extract, post, ${JSON.stringify(options)});
  } catch (e) {
    post({ type: 'detail', index: ${JSON.stringify(options.index)}, detail: null });
  }`);
}
