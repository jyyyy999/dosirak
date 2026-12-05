/**
 * 웹뷰에 주입하는 스크립트를 가짜 학교 페이지(jsdom)에서 그대로 실행한다.
 * 다음 달 이동은 실제 페이지처럼 클릭 → 잠시 뒤 목록 교체로 흉내 낸다.
 */
import { syuEclass } from '@/features/school-import/adapters/syuEclass';
import { buildInjectedScript, functionSource } from '@/features/school-import/pageScript';
import type { PageMessage } from '@/features/school-import/types';
import { DECEMBER, JANUARY, loadPage, mainPage } from '@/testing/syuEclassFixture';

type Page = ReturnType<typeof loadPage>;

const FAST = { intervalMs: 5, timeoutMs: 150 };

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
