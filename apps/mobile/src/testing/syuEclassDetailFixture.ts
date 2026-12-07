/**
 * 테스트 전용. 앱 코드에서 import하지 않는다.
 *
 * 삼육대 e-Class 과제 상세 화면을 흉내 낸 HTML(2026-12 확인한 구조). 과목·과제명·답안은 가짜다.
 * 내용은 table.bbsview의 직계 행: th + td = 항목, td.textviewer = 본문, "제출일시" 아래는 답안.
 */

const HOST = 'https://lms.suwings.syu.ac.kr';
export const DETAIL_URL = {
  reportView: `${HOST}/ilos/st/course/report_view_form.acl`,
  reportResult: `${HOST}/ilos/st/course/report_result_form.acl`,
  project: `${HOST}/ilos/st/course/project_view_form.acl`,
  exam: `${HOST}/ilos/st/course/test_view_form.acl`,
};

const row = (label: string, value: string) => `<tr><th>${label}</th><td>${value}</td></tr>`;
const body = (html: string) => `<tr><td class="textviewer" colspan="4">${html}</td></tr>`;

/** 상세 화면 틀: 위쪽 메뉴·과목명 + 내용 표 + 아래 버튼 */
export function detailPage(rows: string): string {
  return `
  <div id="header"><a href="#">과목방</a><span class="welcome_subject">가상경영론(901-01)</span></div>
  <div id="content">
    <table class="bbsview">
      <caption>과제</caption>
      <colgroup><col width="15%"><col width="85%"></colgroup>
      <tbody>${rows}</tbody>
    </table>
    <div class="btn_area"><a href="#" class="btntype">목록</a></div>
  </div>`;
}

/** 과제 설명: 문단·줄바꿈·표·스크립트·스타일이 섞여 있다. */
const REPORT_BODY = `
  <style>.hidden { display: none; }</style>
  <p>가상 기업 하나를 골라 경영 전략을 분석하세요.</p>
  <p>분량: A4 2쪽<br>글자 크기: 10pt</p>
  <table><tr><th>평가 항목</th><td>비율</td></tr><tr><th>분석</th><td>70%</td></tr></table>
  <script>window.leak = '스크립트 내용';</script>
  <p>  제출 전에   맞춤법을 확인하세요.  </p>`;

const REPORT_ROWS =
  row('제목', '가상 기업 분석 보고서') +
  `<tr><th>게시일</th><td>2026.11.30 오전 10:00</td></tr><tr><th>마감일</th><td>2026.12.10 오후 11:59</td></tr>` +
  row('배점', '20') +
  row('점수공개', '공개') +
  row('지각제출', '허용 안 함') +
  row('제출방식', '파일 제출') +
  row(
    '첨부파일',
    '<a href="#" onclick="return false;">가짜_보고서_양식.hwp</a> <a href="#">평가 기준.pdf</a>',
  ) +
  body(REPORT_BODY);

/** 아직 안 낸 과제(report_view_form.acl) */
export const REPORT_VIEW = detailPage(REPORT_ROWS);

/** 이미 낸 과제(report_result_form.acl). 답안 본문에 표가 있다(항목처럼 생긴 th·td 포함). */
export const REPORT_RESULT = detailPage(
  REPORT_ROWS +
    row('제출일시', '2026.12.05 오후 3:20') +
    row('첨부파일', '<a href="#">내_답안_파일.docx</a>') +
    body(`
      <p>가상 답안: 우리 조는 가짜 회사를 골랐습니다.</p>
      <table>
        <tr><th>배점</th><td>답안 속 표 값</td></tr>
        <tr><th>제출방식</th><td>답안 속 제출방식</td></tr>
      </table>`),
);

/** 팀 프로젝트(project_view_form.acl) */
export const PROJECT_VIEW = detailPage(
  row('프로젝트명', '가상 앱 기획') +
    row('게시일', '2026.11.20') +
    row('마감일', '2026.12.18 오후 6:00') +
    row('배점', '30') +
    row('팀배정방식', '교수자 배정') +
    row('제출방식', '팀장 제출') +
    body('<div>팀별로 가상 앱을 하나 기획합니다.</div><div>발표는 10분입니다.</div>'),
);

/** 온라인 시험(test_view_form.acl) */
export const EXAM_VIEW = detailPage(
  row('제목', '가짜 통계 퀴즈 2') +
    row('시험형태', '온라인 시험') +
    row('시작시간', '2026.12.09 오전 9:00') +
    row('종료시간', '2026.12.09 오전 10:00') +
    row('시험시간', '30분') +
    row('배점', '10') +
    body('<p>시작하면 중간에 멈출 수 없어요.</p>'),
);

/** 영어 화면의 낸 과제(report_result_form.acl) */
export const REPORT_RESULT_EN = detailPage(
  row('Title', '[Assignments]가상 성찰일지') +
    `<tr><th>Posted</th><td>Nov 30, 2026 AM 10:00</td></tr><tr><th>Due Date</th><td>Dec 10, 2026 PM 11:59</td></tr>` +
    row('Points', '10') +
    row('Score Open', 'Open') +
    row('Late Submission', 'Not Allowed') +
    row('Submission Type', 'Text') +
    row('Grading Rubric', '가짜 기준') +
    row('Attachments', '<a href="#">fake_form.pdf</a>') +
    body('<p>Write a short fake reflection.</p>') +
    row('Submission Date', 'Dec 05, 2026 PM 03:20') +
    body('<p>가상 답안 내용</p>'),
);
