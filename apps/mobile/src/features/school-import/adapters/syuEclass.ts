/* eslint-disable no-var -- 웹뷰에 주입하는 함수는 바벨이 바꾸지 않도록 var만 쓴다(types.ts 참고). */
/**
 * 삼육대학교 e-Class(ILOS) 어댑터.
 *
 * 메인(main_form.acl)의 일정 목록 구조(2026-12 확인):
 *   .schedule_view_list_form 의 자식이 반복된다.
 *   - .schedule_view_list_box  : 제목 = "div > span", D-day = .schedule_view_title
 *   - .schedule_view_detail_box: 과제면 a.site-link 안 .schedule_view_title = "과목명(분반)",
 *                                .schedule_view_txt = "마감일 : 2026.12.06 오후 11:59" (+ "상태 : 미제출")
 *                                학사 일정이면 a.site-link 없이 날짜만("2026.12.11")
 *   - .schedule_view_div_line  : 구분선
 * 화면 구조는 바뀔 수 있으므로 __tests__/syuEclass.test.ts의 픽스처로 고정한다.
 *
 * 아래 두 함수는 웹뷰에 소스 그대로 주입된다. 작성 규칙은 types.ts의 SchoolAdapter 주석 참고.
 */
import type { ExtractResult, PageControls, SchoolAdapter } from '../types';

const HOST = 'lms.suwings.syu.ac.kr';

export function extractSyuEclass(doc: ParentNode): ExtractResult {
  'show source';
  var LIST = 'schedule_view_list_box';
  var DETAIL = 'schedule_view_detail_box';

  function clean(el: Element | null): string {
    return el ? (el.textContent || '').replace(/\s+/g, ' ').trim() : '';
  }
  function has(el: Element, name: string): boolean {
    return (' ' + (el.getAttribute('class') || '') + ' ').indexOf(' ' + name + ' ') >= 0;
  }
  function pad(n: number): string {
    return n < 10 ? '0' + n : String(n);
  }
  function titleOf(box: Element): string {
    var spans = box.querySelectorAll('div > span');
    for (var i = 0; i < spans.length; i++) {
      var span = spans[i] as Element;
      if (has(span, 'schedule_view_title')) continue;
      var t = clean(span);
      if (t) return t;
    }
    return '';
  }
  function parseWhen(s: string): { dueAt: string; allDay: boolean } | null {
    // 학교 화면 언어에 따라 날짜 모양이 다르다(2026-12 실기기 확인).
    //   한국어: "2026.12.06 오후 11:59", "2026.12.11"
    //   영어:   "Dec 06, 2026 PM 11:59", "12/11/2026", "12/08/2026 ~ 12/14/2026"(기간이면 시작일)
    var MONTHS = 'janfebmaraprmayjunjulaugsepoctnovdec';
    var y = 0;
    var mo = 0;
    var d = 0;
    var rest = '';
    var m = /(\d{4})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\.?/.exec(s);
    if (m) {
      y = Number(m[1]);
      mo = Number(m[2]);
      d = Number(m[3]);
    } else {
      m = /\b([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})/.exec(s);
      if (m) {
        var idx = MONTHS.indexOf(m[1]!.toLowerCase());
        if (idx < 0 || idx % 3 !== 0) return null;
        mo = idx / 3 + 1;
        d = Number(m[2]);
        y = Number(m[3]);
      } else {
        m = /(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(s);
        if (!m) return null;
        mo = Number(m[1]);
        d = Number(m[2]);
        y = Number(m[3]);
      }
    }
    rest = s.slice(m.index + m[0].length);
    var last = new Date(Date.UTC(y, mo, 0)).getUTCDate();
    if (mo < 1 || mo > 12 || d < 1 || d > last) return null;
    var date = y + '-' + pad(mo) + '-' + pad(d);
    // 시간은 날짜 바로 뒤에서만 찾는다(기간 표기 "~ 12/14/2026"의 숫자를 시간으로 오해하지 않게).
    var t = /^\s*(오전|오후|AM|PM|am|pm)?\s*(\d{1,2})\s*:\s*(\d{2})\s*(AM|PM|am|pm)?/.exec(rest);
    if (!t) return { dueAt: date + 'T00:00:00+09:00', allDay: true };
    var h = Number(t[2]);
    var min = Number(t[3]);
    var half = (t[1] || t[4] || '').toUpperCase();
    if (half) {
      if (h < 1 || h > 12) return null;
      var pm = half === '오후' || half === 'PM';
      if (pm) h = h === 12 ? 12 : h + 12;
      else h = h === 12 ? 0 : h;
    }
    if (h > 23 || min > 59) return null;
    return { dueAt: date + 'T' + pad(h) + ':' + pad(min) + ':00+09:00', allDay: false };
  }
  function splitCourse(s: string): { name: string; section: string } {
    var m = /^(.*?)\s*\(([^()]*)\)\s*$/.exec(s);
    if (m && m[1]) return { name: m[1].trim(), section: m[2]!.trim() };
    return { name: s, section: '' };
  }
  function parsePair(listBox: Element, detail: Element): ExtractResult['items'][number] | null {
    var title = titleOf(listBox);
    var link = detail.querySelector('a.site-link');
    var txts = detail.querySelectorAll('.schedule_view_txt');
    var lines: string[] = [];
    for (var i = 0; i < txts.length; i++) lines.push(clean(txts[i] as Element));
    var txt = lines.join('\n');
    if (link) {
      var due = /(?:마감일|Due\s*Date)\s*:?\s*([^\n]*)/i.exec(txt);
      var when = parseWhen(due ? due[1]! : txt);
      if (!title || !when) return null;
      var item: ExtractResult['items'][number] = {
        title: title,
        dueAt: when.dueAt,
        allDay: when.allDay,
        kind: 'assignment',
      };
      var course = clean(link.querySelector('.schedule_view_title'));
      if (course) {
        var parts = splitCourse(course);
        item.courseName = parts.name;
        if (parts.section) item.section = parts.section;
      }
      var status = /(?:상태|Status)\s*:?\s*(미제출|제출|Not\s*Submitted|Submitted)/i.exec(txt);
      if (status) item.status = /^(제출|submitted)$/i.test(status[1]!) ? '제출' : '미제출';
      return item;
    }
    var day = parseWhen(txt);
    if (!title) title = titleOf(detail);
    if (!title || !day) return null;
    return { title: title, dueAt: day.dueAt, allDay: day.allDay, kind: 'academic' };
  }

  var items: ExtractResult['items'] = [];
  var skipped = 0;
  var forms = doc.querySelectorAll('.schedule_view_list_form');
  for (var f = 0; f < forms.length; f++) {
    var children = (forms[f] as Element).children;
    var pending: Element | null = null;
    for (var c = 0; c < children.length; c++) {
      var el = children[c] as Element;
      if (has(el, LIST)) {
        if (pending) skipped++;
        pending = el;
      } else if (has(el, DETAIL)) {
        var parsed = pending ? parsePair(pending, el) : null;
        if (parsed) items.push(parsed);
        else skipped++;
        pending = null;
      }
    }
    if (pending) skipped++;
  }
  return { items: items, skipped: skipped };
}

export function createSyuEclassControls(): PageControls {
  'show source';
  function label(el: Element): string {
    var parts = [
      el.getAttribute('title'),
      el.getAttribute('alt'),
      el.getAttribute('aria-label'),
      el.getAttribute('value'),
      el.textContent,
    ];
    return parts.join(' ').replace(/\s+/g, '');
  }
  function visible(el: Element | null): boolean {
    var view = el && el.ownerDocument ? el.ownerDocument.defaultView : null;
    for (var node = el; node; node = node.parentElement) {
      var style = view && view.getComputedStyle ? view.getComputedStyle(node) : null;
      if (style && (style.display === 'none' || style.visibility === 'hidden')) return false;
    }
    return !!el;
  }
  function find(doc: Document, words: string[]): HTMLElement | null {
    // 버튼·링크를 먼저 찾고, 없을 때만 글자 요소를 본다. 일정 영역 안의 것을 우선한다.
    var groups = ['a, button, input[type="button"], img', 'span, li, label'];
    for (var g = 0; g < groups.length; g++) {
      var nodes = doc.querySelectorAll(groups[g]!);
      var fallback: HTMLElement | null = null;
      for (var i = 0; i < nodes.length; i++) {
        var el = nodes[i] as HTMLElement;
        var text = label(el);
        for (var w = 0; w < words.length; w++) {
          if (text.indexOf(words[w]!) < 0 || !visible(el)) continue;
          var target = (el.closest('a, button') as HTMLElement | null) || el;
          if (el.closest('[class*="schedule"]')) return target;
          if (!fallback) fallback = target;
        }
      }
      if (fallback) return fallback;
    }
    return null;
  }
  function lists(doc: Document): NodeListOf<Element> {
    return doc.querySelectorAll('.schedule_view_list_form');
  }
  return {
    hasSchedule: function (doc: Document): boolean {
      // 로그인 칸이 보이면 아직 로그인 전이다(값은 읽지 않고 있는지만 본다).
      if (visible(doc.querySelector('input[type="password"]'))) return false;
      // 로그인 전 화면에도 schedule이 들어간 요소가 있을 수 있어, 실제 일정 목록 틀이 있을 때만 준비로 본다.
      return !!doc.querySelector('.schedule_view_list_form');
    },
    isListShown: function (doc: Document): boolean {
      var found = lists(doc);
      for (var i = 0; i < found.length; i++) if (visible(found[i]!)) return true;
      return false;
    },
    showList: function (doc: Document): boolean {
      var toggle = find(doc, ['목록보기', '목록']);
      if (!toggle) return false;
      toggle.click();
      return true;
    },
    goNext: function (doc: Document): boolean {
      var next = find(doc, ['다음달이동', '다음달']);
      if (!next) return false;
      next.click();
      return true;
    },
    isLoaded: function (doc: Document): boolean {
      var found = lists(doc);
      for (var i = 0; i < found.length; i++) {
        var form = found[i]!;
        if (form.querySelector('.schedule_view_list_box')) return true;
        if (/일정이\s*없|등록된\s*일정|없습니다/.test(form.textContent || '')) return true;
      }
      return false;
    },
    describe: function (doc: Document): string {
      // 개수와 주소 경로만. 일정 제목·과목명 같은 내용은 담지 않는다.
      var forms = lists(doc);
      var visibleForms = 0;
      var direct = 0;
      for (var i = 0; i < forms.length; i++) {
        if (visible(forms[i]!)) visibleForms++;
        var kids = forms[i]!.children;
        for (var k = 0; k < kids.length; k++) {
          var cls = ' ' + (kids[k]!.getAttribute('class') || '') + ' ';
          if (cls.indexOf(' schedule_view_list_box ') >= 0) direct++;
        }
      }
      var path = (doc.location && doc.location.pathname) || '';
      return [
        'path=' + path,
        'form=' + forms.length + '/' + visibleForms,
        'box=' + doc.querySelectorAll('.schedule_view_list_box').length,
        'direct=' + direct,
        'detail=' + doc.querySelectorAll('.schedule_view_detail_box').length,
        'link=' + doc.querySelectorAll('.schedule_view_detail_box a.site-link').length,
        'sched=' + doc.querySelectorAll('[class*="schedule"]').length,
        'frame=' + doc.querySelectorAll('iframe, frame').length,
      ].join(' ');
    },
    signature: function (doc: Document): string {
      var found = lists(doc);
      var text = '';
      for (var i = 0; i < found.length; i++) text += (found[i]!.textContent || '') + '|';
      return found.length + ':' + text.replace(/\s+/g, ' ');
    },
  };
}

export const syuEclass: SchoolAdapter = {
  id: 'syu-eclass',
  schoolName: '삼육대학교',
  systemName: 'e-Class',
  startUrl: `https://${HOST}/ilos/main/main_form.acl`,
  // TODO(x1): 실제 로그아웃 주소는 기기에서 확인 필요(ILOS 공통 경로로 추정).
  logoutUrl: `https://${HOST}/ilos/lo/logout.acl`,
  // 폰 브라우저면 모바일 화면으로 바뀔 수 있어, 파서가 아는 PC 화면을 받는다(2026-12 PC 화면 기준).
  userAgent:
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15',
  pageCount: 2,
  isReadyPage(url: string): boolean {
    const match = /^https:\/\/([^/?#]+)(\/[^?#]*)?/.exec(url);
    return !!match && match[1] === HOST && match[2] === '/ilos/main/main_form.acl';
  },
  extract: extractSyuEclass,
  createPageControls: createSyuEclassControls,
};
