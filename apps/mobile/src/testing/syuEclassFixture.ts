/**
 * 테스트 전용. 앱 코드에서 import하지 않는다.
 *
 * 삼육대 e-Class 메인 일정 목록을 흉내 낸 HTML(2026-12 확인한 구조). 과목·과제명은 가짜다.
 * 학교 화면이 바뀌면 여기를 실제 구조에 맞게 고치고 테스트로 파서를 고정한다.
 */
import { JSDOM } from 'jsdom';

/**
 * 웹 페이지처럼 쓸 DOM. jest-expo 기본 환경은 jsdom 환경과 함께 못 써서 직접 만든다.
 * outside-only라 window.eval로 주입 스크립트를 실행할 수 있다.
 */
export function loadPage(html: string, url?: string): JSDOM['window'] {
  return new JSDOM(`<!DOCTYPE html><body>${html}</body>`, {
    runScripts: 'outside-only',
    ...(url ? { url } : {}),
  }).window;
}

export function assignmentPair(opts: {
  title: string;
  dday?: string;
  course: string;
  txt: string[];
}): string {
  return `
  <div class="schedule_view_list_box">
    <div class="schedule_view_title">${opts.dday ?? 'D-5'}</div>
    <div><span>${opts.title}</span></div>
  </div>
  <div class="schedule_view_detail_box">
    <a href="#" class="site-link">
      <div class="schedule_view_title">${opts.course}</div>
      ${opts.txt.map((t) => `<div class="schedule_view_txt">${t}</div>`).join('')}
    </a>
  </div>
  <div class="schedule_view_div_line"></div>`;
}

export function academicPair(title: string, date: string): string {
  return `
  <div class="schedule_view_list_box">
    <div class="schedule_view_title">D-10</div>
    <div><span>${title}</span></div>
  </div>
  <div class="schedule_view_detail_box">
    <div>${title}</div>
    <div class="schedule_view_txt">${date}</div>
  </div>
  <div class="schedule_view_div_line"></div>`;
}

export function listForm(...pairs: string[]): string {
  return `<div class="schedule_view_list_form">${pairs.join('')}</div>`;
}

/** 12월 목록: 과제 3개 + 학사 일정 1개 */
export const DECEMBER = listForm(
  assignmentPair({
    title: '가상 모델 발표자료',
    dday: '오늘',
    course: '가상경영론(901-01)',
    txt: ['마감일 : 2026.12.06 오후 11:59', '상태 : 미제출'],
  }),
  assignmentPair({
    title: '연습 문제 3',
    course: '가짜통계학(902-02)',
    txt: ['마감일 : 2026.12.08 오전 9:05 상태 : 제출'],
  }),
  assignmentPair({
    title: '조별 보고서',
    course: '캡스톤디자인(1)(903-01)',
    txt: ['마감일 : 2026.12.10 오전 12:30'],
  }),
  academicPair('기말고사 기간', '2026.12.11'),
);

/** 1월 목록: 과제 1개(12월 목록과 하나 겹침 없음) */
export const JANUARY = listForm(
  assignmentPair({
    title: '학기말 회고',
    course: '가상경영론(901-01)',
    txt: ['마감일 : 2027.01.04 오후 12:00'],
  }),
);

/** 메인 화면 일정 영역: 목록·달력 전환 링크와 다음 달 이동 링크 */
export function mainPage(list: string, opts: { calendar?: boolean } = {}): string {
  return `
  <div class="schedule_area">
    <div class="schedule_header">
      <a href="#" id="prev" title="이전달이동"><img alt="이전달이동" src="prev.png"></a>
      <span class="month">2026.12</span>
      <a href="#" id="next" title="다음달이동"><img alt="다음달이동" src="next.png"></a>
      <a href="#" id="to-calendar">달력보기</a>
      <a href="#" id="to-list">목록보기</a>
    </div>
    <div id="calendar" style="display: ${opts.calendar ? 'block' : 'none'}">달력</div>
    <div id="list" style="display: ${opts.calendar ? 'none' : 'block'}">${list}</div>
  </div>`;
}

/** 영어 화면 12월 목록(학교 화면 언어가 English일 때, 2026-12 실기기 확인) */
export const DECEMBER_EN = listForm(
  assignmentPair({
    title: '[Team Project]가상 모델 발표자료',
    dday: 'Today',
    course: 'Virtual Management(901-01)',
    txt: ['Due Date : Dec 06, 2026 PM 11:59'],
  }),
  assignmentPair({
    title: '[Assignments]가상 성찰일지',
    dday: 'Today',
    course: 'Fake Programming(902-01)',
    txt: ['Due Date : Dec 06, 2026 PM 11:59', '상태 : Not Submitted'],
  }),
  assignmentPair({
    title: '[Assignments]아침 퀴즈',
    course: 'Fake Statistics(903-01)',
    txt: ['Due Date : Dec 15, 2026 AM 12:30', '상태 : Submitted'],
  }),
  academicPair('[대학]가상 학기 오픈', '12/11/2026'),
  academicPair('[대학]가상 기말고사', '12/08/2026 ~ 12/14/2026'),
);
