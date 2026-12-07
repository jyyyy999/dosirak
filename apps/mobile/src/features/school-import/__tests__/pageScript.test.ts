/**
 * 웹뷰에 주입하는 스크립트를 가짜 학교 페이지(jsdom)에서 그대로 실행한다.
 * 다음 달 이동은 실제 페이지처럼 클릭 → 잠시 뒤 목록 교체로 흉내 낸다.
 */
import { syuEclass } from '@/features/school-import/adapters/syuEclass';
import {
  buildDetailScript,
  buildInjectedScript,
  buildOpenItemScript,
  functionSource,
} from '@/features/school-import/pageScript';
import type { PageMessage } from '@/features/school-import/types';
import { DETAIL_URL, PROJECT_VIEW, REPORT_RESULT } from '@/testing/syuEclassDetailFixture';
import { DECEMBER, JANUARY, loadPage, mainPage } from '@/testing/syuEclassFixture';

type Page = ReturnType<typeof loadPage>;

const FAST = { intervalMs: 5, timeoutMs: 600 };

function run(page: Page, script: string): Promise<PageMessage> {
  return new Promise((resolve) => {
    Object.assign(page, {
      ReactNativeWebView: {
        postMessage: (data: string) => resolve(JSON.parse(data) as PageMessage),
      },
    });
    // 쿠키를 읽으면 테스트가 실패하도록 지킨다.
    Object.defineProperty(page.document, 'cookie', {
      get: () => {
        throw new Error('쿠키를 읽으면 안 된다');
      },
    });
    const result = page.eval(script) as unknown;
    expect(result).toBe(true); // injectJavaScript는 마지막 값이 true여야 경고가 없다.
  });
}

/** 다음달이동을 누르면 실제 페이지처럼 잠시 뒤(POST 응답 후) 목록이 바뀐다. */
function wireNextMonth(page: Page, next: string): void {
  page.document.getElementById('next')!.addEventListener('click', (e) => {
    e.preventDefault();
    page.setTimeout(() => {
      page.document.getElementById('list')!.innerHTML = next;
    }, 20);
  });
}

describe('functionSource', () => {
  it("'show source' 함수는 소스를, 소스가 없는 함수는 null을 준다", () => {
    expect(functionSource(syuEclass.extract)).toContain('schedule_view_list_form');
    expect(functionSource(Math.max)).toBeNull();
    expect(functionSource(() => 1)).toBeNull(); // 지시어 없는 함수는 주입하지 않는다
  });
});

describe('buildInjectedScript', () => {
  const script = buildInjectedScript(syuEclass, FAST)!;

  it('쿠키·입력값에 손대는 코드가 없다', () => {
    expect(script).not.toBeNull();
    expect(script).not.toMatch(/cookie|localStorage|sessionStorage|XMLHttpRequest|fetch\(/i);
    expect(script).not.toMatch(/\.value\b/);
  });

  it('이번 달을 읽고 다음 달로 넘겨 다시 읽는다', async () => {
    const page = loadPage(mainPage(DECEMBER));
    wireNextMonth(page, JANUARY);
    const message = await run(page, script);
    expect(message).toMatchObject({ type: 'result', pages: 2, skipped: 0 });
    if (message.type !== 'result') throw new Error(message.type);
    expect(message.items.map((i) => i.title)).toEqual([
      '가상 모델 발표자료',
      '연습 문제 3',
      '조별 보고서',
      '기말고사 기간',
      '학기말 회고',
    ]);
    // 상세를 열 수 있게 몇 번째 달·몇 번째 링크인지 남긴다.
    expect(message.items.map((i) => [i.page, i.linkIndex])).toEqual([
      [0, 0],
      [0, 1],
      [0, 2],
      [0, undefined],
      [1, 0],
    ]);
  });

  it('다음 달 목록이 바뀌지 않으면 이번 달만 보낸다', async () => {
    const page = loadPage(mainPage(DECEMBER));
    const message = await run(page, script);
    expect(message).toMatchObject({ type: 'result', pages: 1 });
  });

  it('겹치는 일정은 한 번만 담는다', async () => {
    const page = loadPage(mainPage(DECEMBER));
    wireNextMonth(page, `${DECEMBER}${JANUARY}`);
    const message = await run(page, script);
    if (message.type !== 'result') throw new Error(message.type);
    expect(message.items).toHaveLength(5);
  });

  it('달력 보기면 목록 보기로 바꾼 뒤 읽는다', async () => {
    const page = loadPage(mainPage(DECEMBER, { calendar: true }));
    page.document.getElementById('to-list')!.addEventListener('click', () => {
      page.setTimeout(() => {
        page.document.getElementById('calendar')!.style.display = 'none';
        page.document.getElementById('list')!.style.display = 'block';
      }, 10);
    });
    const message = await run(page, script);
    expect(message).toMatchObject({ type: 'result' });
  });

  it('로그인 전 화면이면 not-ready', async () => {
    const page = loadPage('<form><input type="password" name="pw"></form>');
    expect(await run(page, script)).toEqual({ type: 'not-ready' });
  });

  it('목록을 끝내 못 찾으면 error', async () => {
    const page = loadPage(mainPage(DECEMBER, { calendar: true })); // 목록 보기를 눌러도 안 바뀜
    expect(await run(page, script)).toEqual({ type: 'error', reason: 'list-not-found' });
  });

  it('빈 목록이면 0개 결과와 내용 없는 요약을 보낸다', async () => {
    const page = loadPage(mainPage('<div class="schedule_view_list_form"></div>'));
    const message = await run(page, script);
    expect(message).toMatchObject({ type: 'result', items: [], skipped: 0 });
    if (message.type !== 'result') throw new Error(message.type);
    expect(message.debug).toMatch(/form=1\/1 box=0 direct=0 detail=0/);
  });

  it('목록 틀이 먼저 뜨고 일정이 나중에 들어와도 기다렸다 읽는다', async () => {
    const page = loadPage(mainPage('<div class="schedule_view_list_form" id="late"></div>'));
    page.setTimeout(() => {
      page.document.getElementById('list')!.innerHTML = DECEMBER;
    }, 40);
    const message = await run(page, script);
    if (message.type !== 'result') throw new Error(message.type);
    expect(message.items.length).toBeGreaterThan(0);
  });

  it('요약에는 일정 내용이 들어가지 않는다', async () => {
    const page = loadPage(mainPage(DECEMBER));
    const message = await run(page, script);
    if (message.type !== 'result') throw new Error(message.type);
    expect(message.debug).toBeDefined();
    expect(message.debug).not.toMatch(/발표|문제|보고서|기말/);
  });
});

describe('과제 상세 스크립트', () => {
  function listen(page: Page): Promise<PageMessage> {
    return new Promise((resolve) => {
      Object.assign(page, {
        ReactNativeWebView: {
          postMessage: (data: string) => resolve(JSON.parse(data) as PageMessage),
        },
      });
      Object.defineProperty(page.document, 'cookie', {
        get: () => {
          throw new Error('쿠키를 읽으면 안 된다');
        },
      });
    });
  }

  const items = syuEclass.extract(loadPage(mainPage(DECEMBER)).document).items;

  it('목록이 뜨면 linkIndex번째 과제 링크를 누르고, 아무것도 보내지 않는다', async () => {
    const page = loadPage(
      mainPage('<div class="schedule_view_list_form" id="late"></div>'),
      syuEclass.startUrl,
    );
    page.setTimeout(() => {
      page.document.getElementById('list')!.innerHTML = DECEMBER;
    }, 20);
    const clicked = new Promise<string>((resolve) => {
      page.document.addEventListener('click', (e) => {
        const link = (e.target as Element).closest('a.site-link');
        if (link) resolve(link.querySelector('.schedule_view_title')!.textContent ?? '');
      });
    });
    const posted = jest.fn();
    Object.assign(page, { ReactNativeWebView: { postMessage: posted } });
    const script = buildOpenItemScript(syuEclass, {
      index: 7,
      item: items[1]!,
      ...FAST,
    })!;
    expect(script).not.toMatch(/cookie|localStorage|sessionStorage|XMLHttpRequest|fetch\(/i);
    expect(page.eval(script)).toBe(true);
    expect(await clicked).toBe('가짜통계학(902-02)');
    expect(posted).not.toHaveBeenCalled();
  });

  it('달력 보기면 목록 보기로 바꾼 뒤 누른다', async () => {
    const page = loadPage(mainPage(DECEMBER, { calendar: true }), syuEclass.startUrl);
    page.document.getElementById('to-list')!.addEventListener('click', () => {
      page.setTimeout(() => {
        page.document.getElementById('calendar')!.style.display = 'none';
        page.document.getElementById('list')!.style.display = 'block';
      }, 10);
    });
    const clicked = new Promise<boolean>((resolve) => {
      page.document
        .querySelectorAll('a.site-link')[0]!
        .addEventListener('click', () => resolve(true));
    });
    page.eval(
      buildOpenItemScript(syuEclass, {
        index: 0,
        item: items[0]!,
        ...FAST,
      })!,
    );
    expect(await clicked).toBe(true);
  });

  it('누를 링크가 없으면 상세 없음을 보낸다', async () => {
    const page = loadPage(mainPage(DECEMBER), syuEclass.startUrl);
    const message = listen(page);
    page.eval(
      buildOpenItemScript(syuEclass, {
        index: 3,
        item: { ...items[0]!, title: '없는 과제' },
        ...FAST,
      })!,
    );
    expect(await message).toEqual({ type: 'detail', index: 3, detail: null });
  });

  it('상세 화면을 읽어 항목 번호와 함께 보낸다(답안은 담지 않는다)', async () => {
    const page = loadPage(REPORT_RESULT, DETAIL_URL.reportResult);
    const message = listen(page);
    const script = buildDetailScript(syuEclass, { index: 2, ...FAST })!;
    expect(script).not.toMatch(/cookie|localStorage|sessionStorage|XMLHttpRequest|fetch\(/i);
    expect(page.eval(script)).toBe(true);
    const result = await message;
    expect(result).toMatchObject({
      type: 'detail',
      index: 2,
      detail: { kind: 'report', submittedAt: '2026-12-05T15:20:00+09:00' },
    });
    expect(JSON.stringify(result)).not.toMatch(/답안/);
  });

  it('내용 표가 늦게 떠도 기다렸다 읽고, 끝내 없으면 null', async () => {
    const late = loadPage('<div id="c"></div>', DETAIL_URL.project);
    late.setTimeout(() => {
      late.document.getElementById('c')!.innerHTML = PROJECT_VIEW;
    }, 30);
    const lateMessage = listen(late);
    late.eval(buildDetailScript(syuEclass, { index: 0, ...FAST })!);
    expect(await lateMessage).toMatchObject({ detail: { kind: 'project' } });

    const empty = loadPage('<p>과목방</p>', DETAIL_URL.exam);
    const emptyMessage = listen(empty);
    empty.eval(buildDetailScript(syuEclass, { index: 1, ...FAST })!);
    expect(await emptyMessage).toEqual({ type: 'detail', index: 1, detail: null });
  });
});
