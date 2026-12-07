import {
  createSyuEclassControls,
  extractSyuEclassDetail,
  syuEclass,
} from '@/features/school-import/adapters/syuEclass';
import {
  detailPage,
  EXAM_VIEW,
  PROJECT_VIEW,
  REPORT_RESULT,
  REPORT_RESULT_EN,
  REPORT_VIEW,
} from '@/testing/syuEclassDetailFixture';
import { buildDetailScript, buildOpenItemScript } from '../pageScript';
import { detailTargets } from '../detailFlow';
import { DECEMBER, loadPage, mainPage } from '@/testing/syuEclassFixture';

const load = (html: string): Document => loadPage(html).document;
const PATH = {
  reportView: '/ilos/st/course/report_view_form.acl',
  reportResult: '/ilos/st/course/report_result_form.acl',
  project: '/ilos/st/course/project_view_form.acl',
  exam: '/ilos/st/course/test_view_form.acl',
};

describe('extractSyuEclassDetail', () => {
  it('과제 화면: 항목·설명(줄바꿈 유지, 스크립트·스타일 제외)·첨부 이름', () => {
    const detail = extractSyuEclassDetail(load(REPORT_VIEW), PATH.reportView);
    expect(detail).toEqual({
      kind: 'report',
      fields: [
        { label: '제목', value: '가상 기업 분석 보고서' },
        { label: '게시일', value: '2026.11.30 오전 10:00' },
        { label: '마감일', value: '2026.12.10 오후 11:59' },
        { label: '배점', value: '20' },
        { label: '점수공개', value: '공개' },
        { label: '지각제출', value: '허용 안 함' },
        { label: '제출방식', value: '파일 제출' },
      ],
      description: [
        '가상 기업 하나를 골라 경영 전략을 분석하세요.',
        '',
        '분량: A4 2쪽',
        '글자 크기: 10pt',
        '',
        '평가 항목 비율',
        '분석 70%',
        '',
        '제출 전에 맞춤법을 확인하세요.',
      ].join('\n'),
      attachments: ['가짜_보고서_양식.hwp', '평가 기준.pdf'],
    });
    expect(detail?.description).not.toMatch(/스크립트|hidden/);
  });

  it('낸 과제 화면: 제출일시 아래 답안(본문 속 표 포함)은 읽지 않고 제출 시각만 쓴다', () => {
    const detail = extractSyuEclassDetail(load(REPORT_RESULT), PATH.reportResult);
    expect(detail?.kind).toBe('report');
    expect(detail?.submittedAt).toBe('2026-12-05T15:20:00+09:00');
    // 설명은 제출일시 앞의 첫 본문뿐이다.
    expect(detail?.description).toMatch(/^가상 기업 하나를 골라/);
    const everything = JSON.stringify(detail);
    expect(everything).not.toMatch(/답안|내_답안_파일/);
    // 답안 속 표의 "배점"·"제출방식"이 항목에 섞이지 않는다.
    expect(detail?.fields.filter((f) => f.label === '배점')).toEqual([
      { label: '배점', value: '20' },
    ]);
    expect(detail?.fields.find((f) => f.label === '제출방식')?.value).toBe('파일 제출');
    expect(detail?.attachments).toEqual(['가짜_보고서_양식.hwp', '평가 기준.pdf']);
  });

  it('팀 프로젝트 화면', () => {
    const detail = extractSyuEclassDetail(load(PROJECT_VIEW), PATH.project);
    expect(detail).toEqual({
      kind: 'project',
      fields: [
        { label: '제목', value: '가상 앱 기획' },
        { label: '게시일', value: '2026.11.20' },
        { label: '마감일', value: '2026.12.18 오후 6:00' },
        { label: '배점', value: '30' },
        { label: '팀배정방식', value: '교수자 배정' },
        { label: '제출방식', value: '팀장 제출' },
      ],
      description: '팀별로 가상 앱을 하나 기획합니다.\n\n발표는 10분입니다.',
      attachments: [],
    });
  });

  it('시험 화면', () => {
    const detail = extractSyuEclassDetail(load(EXAM_VIEW), PATH.exam);
    expect(detail?.kind).toBe('exam');
    expect(detail?.fields.map((f) => f.label)).toEqual([
      '제목',
      '시험형태',
      '시작시간',
      '종료시간',
      '시험시간',
      '배점',
    ]);
    expect(detail?.description).toBe('시작하면 중간에 멈출 수 없어요.');
    expect(detail?.submittedAt).toBeUndefined();
  });

  it('영어 화면: 라벨을 표준 라벨로 바꾸고 모르는 라벨은 그대로 둔다', () => {
    const detail = extractSyuEclassDetail(load(REPORT_RESULT_EN), PATH.reportResult);
    expect(detail).toEqual({
      kind: 'report',
      fields: [
        { label: '제목', value: '[Assignments]가상 성찰일지' },
        { label: '게시일', value: 'Nov 30, 2026 AM 10:00' },
        { label: '마감일', value: 'Dec 10, 2026 PM 11:59' },
        { label: '배점', value: '10' },
        { label: '점수공개', value: 'Open' },
        { label: '지각제출', value: 'Not Allowed' },
        { label: '제출방식', value: 'Text' },
        { label: 'Grading Rubric', value: '가짜 기준' },
      ],
      description: 'Write a short fake reflection.',
      attachments: ['fake_form.pdf'],
      submittedAt: '2026-12-05T15:20:00+09:00',
    });
  });

  it('다른 경로나 내용 표가 없으면 null', () => {
    expect(extractSyuEclassDetail(load(REPORT_VIEW), '/ilos/st/course/online_view_form.acl')).toBe(
      null,
    );
    expect(extractSyuEclassDetail(load('<p>과목방</p>'), PATH.reportView)).toBeNull();
  });

  it('항목은 12개, 값은 200자, 설명은 4000자까지', () => {
    const rows =
      Array.from(
        { length: 15 },
        (_, i) => `<tr><th>항목${i}</th><td>${'가'.repeat(300)}</td></tr>`,
      ).join('') + `<tr><td class="textviewer">${'나'.repeat(5000)}</td></tr>`;
    const detail = extractSyuEclassDetail(load(detailPage(rows)), PATH.reportView)!;
    expect(detail.fields).toHaveLength(12);
    expect(detail.fields[0]!.value).toHaveLength(200);
    expect(detail.description).toHaveLength(4000);
  });
});

describe('상세 화면 훅', () => {
  it('상세 화면 주소만 상세로 본다', () => {
    const host = 'https://lms.suwings.syu.ac.kr';
    for (const path of Object.values(PATH)) {
      expect(syuEclass.isDetailPage(`${host}${path}?ud=x`)).toBe(true);
    }
    expect(syuEclass.isDetailPage(`${host}/ilos/st/course/submain_form.acl`)).toBe(false);
    expect(syuEclass.isDetailPage(`${host}/ilos/main/main_form.acl`)).toBe(false);
    expect(syuEclass.isDetailPage(`https://evil.example.com${PATH.reportView}`)).toBe(false);
    expect(syuEclass.backToList()).toBe(syuEclass.startUrl);
  });

  it('openItem: index번째 과제 링크를 누른다', () => {
    const doc = load(mainPage(DECEMBER));
    const clicked: number[] = [];
    doc
      .querySelectorAll('a.site-link')
      .forEach((a, i) => a.addEventListener('click', () => clicked.push(i)));
    const controls = createSyuEclassControls();
    expect(controls.openItem(doc, 1)).toBe(true);
    expect(controls.openItem(doc, 2)).toBe(true);
    expect(controls.openItem(doc, 9)).toBe(false);
    expect(clicked).toEqual([1, 2]);
  });
});

it('주입 스크립트가 같은 과목·제목·마감의 링크를 한 번 누르고 영어 제출 경계에서 멈춘다', () => {
  const page = loadPage(mainPage(DECEMBER), syuEclass.startUrl);
  const item = syuEclass.extract(page.document).items[1]!;
  const click = jest.fn((event: Event) => event.preventDefault());
  page.document.querySelectorAll('a.site-link')[1]!.addEventListener('click', click);
  const postMessage = jest.fn();
  Object.assign(page, { ReactNativeWebView: { postMessage } });
  page.eval(
    buildOpenItemScript(syuEclass, { index: 1, item: { ...item, courseName: '다른 과목' } })!,
  );
  expect(click).not.toHaveBeenCalled();
  page.eval(buildOpenItemScript(syuEclass, { index: 1, item })!);
  expect(click).toHaveBeenCalledTimes(1);
  page.close();

  const detailPage = loadPage(
    REPORT_RESULT_EN.replace('Submission Date', 'Submitted At').replace('03:20', '03:20:45'),
    new URL(PATH.reportResult, syuEclass.startUrl).href,
  );
  Object.assign(detailPage, { ReactNativeWebView: { postMessage } });
  detailPage.eval(buildDetailScript(syuEclass, { index: 1 })!);
  const data = postMessage.mock.lastCall![0];
  expect(JSON.parse(data).detail.submittedAt).toBe('2026-12-05T15:20:45+09:00');
  expect(data).not.toContain('답안');
  detailPage.close();
});

it('이번 달 과제 중 최대 15개만 상세를 연다', () => {
  const item = syuEclass.extract(load(mainPage(DECEMBER))).items[0]!;
  const rows = Array.from({ length: 20 }, (_, i) => ({ ...item, page: 0, linkIndex: i }));
  expect(detailTargets([{ ...item, page: 1 }, ...rows])).toEqual(
    Array.from({ length: 15 }, (_, i) => i + 1),
  );
});
