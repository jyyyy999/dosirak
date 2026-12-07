import {
  createSyuEclassControls,
  extractSyuEclass,
  syuEclass,
} from '@/features/school-import/adapters/syuEclass';
import {
  academicPair,
  assignmentPair,
  DECEMBER,
  DECEMBER_EN,
  listForm,
  loadPage,
  mainPage,
} from '@/testing/syuEclassFixture';

const load = (html: string): Document => loadPage(html).document;

describe('extractSyuEclass', () => {
  it('과제와 학사 일정을 구분하고 과목명·분반, 오전·오후, 상태를 읽는다', () => {
    const { items, skipped } = extractSyuEclass(load(DECEMBER));
    expect(skipped).toBe(0);
    expect(items).toEqual([
      {
        title: '가상 모델 발표자료',
        courseName: '가상경영론',
        section: '901-01',
        dueAt: '2026-12-06T23:59:00+09:00',
        allDay: false,
        status: '미제출',
        kind: 'assignment',
        linkIndex: 0,
      },
      {
        title: '연습 문제 3',
        courseName: '가짜통계학',
        section: '902-02',
        dueAt: '2026-12-08T09:05:00+09:00',
        allDay: false,
        status: '제출',
        kind: 'assignment',
        linkIndex: 1,
      },
      {
        // 괄호가 들어간 과목명은 마지막 괄호만 분반으로 본다. 오전 12시는 0시.
        title: '조별 보고서',
        courseName: '캡스톤디자인(1)',
        section: '903-01',
        dueAt: '2026-12-10T00:30:00+09:00',
        allDay: false,
        kind: 'assignment',
        linkIndex: 2,
      },
      {
        title: '기말고사 기간',
        dueAt: '2026-12-11T00:00:00+09:00',
        allDay: true,
        kind: 'academic',
      },
    ]);
  });

  it.each([
    ['오전 12:00', '00:00'],
    ['오전 9:05', '09:05'],
    ['오후 12:00', '12:00'],
    ['오후 1:30', '13:30'],
    ['오후 11:59', '23:59'],
    ['23:10', '23:10'],
  ])('마감 "%s"는 %s', (clock, expected) => {
    const html = listForm(
      assignmentPair({ title: '과제', course: '과목', txt: [`마감일 : 2026.12.06 ${clock}`] }),
    );
    expect(extractSyuEclass(load(html)).items[0]?.dueAt).toBe(`2026-12-06T${expected}:00+09:00`);
  });

  it('과제인데 날짜만 있으면 하루 종일, 분반이 없으면 과목명만', () => {
    const html = listForm(
      assignmentPair({ title: '독후감', course: '교양읽기', txt: ['마감일 : 2026.12.20'] }),
    );
    expect(extractSyuEclass(load(html)).items).toEqual([
      {
        title: '독후감',
        courseName: '교양읽기',
        dueAt: '2026-12-20T00:00:00+09:00',
        allDay: true,
        kind: 'assignment',
        linkIndex: 0,
      },
    ]);
  });

  it('파싱 못 한 쌍은 건너뛰고 개수를 센다', () => {
    const html = listForm(
      // 1) 날짜가 틀림
      assignmentPair({
        title: '틀린 날짜',
        course: '과목',
        txt: ['마감일 : 2026.13.40 오후 1:00'],
      }),
      // 2) 시각이 틀림
      assignmentPair({
        title: '틀린 시각',
        course: '과목',
        txt: ['마감일 : 2026.12.01 오후 13:00'],
      }),
      // 3) 날짜 없음
      academicPair('날짜 없는 일정', '추후 공지'),
      // 4) 짝 없는 제목 상자(다음도 제목 상자)
      '<div class="schedule_view_list_box"><div><span>짝 없음</span></div></div>',
      // 정상
      academicPair('종강', '2026.12.19'),
      // 5) 제목 상자 없이 상세만
      '<div class="schedule_view_detail_box"><div class="schedule_view_txt">2026.12.20</div></div>',
      // 6) 마지막에 남은 제목 상자
      '<div class="schedule_view_list_box"><div><span>끝에 남음</span></div></div>',
    );
    const { items, skipped } = extractSyuEclass(load(html));
    expect(items.map((i) => i.title)).toEqual(['종강']);
    expect(skipped).toBe(6);
  });

  it('빈 목록이나 일정 영역이 없으면 0개', () => {
    expect(extractSyuEclass(load(listForm()))).toEqual({ items: [], skipped: 0 });
    expect(extractSyuEclass(load('<p>로그인</p>'))).toEqual({ items: [], skipped: 0 });
  });
});

describe('syuEclass 어댑터', () => {
  it('로그인 후 메인 화면만 준비 완료로 본다', () => {
    expect(syuEclass.isReadyPage('https://lms.suwings.syu.ac.kr/ilos/main/main_form.acl')).toBe(
      true,
    );
    expect(
      syuEclass.isReadyPage('https://lms.suwings.syu.ac.kr/ilos/main/main_form.acl?x=1#top'),
    ).toBe(true);
    expect(
      syuEclass.isReadyPage('https://lms.suwings.syu.ac.kr/ilos/main/member/login_form.acl'),
    ).toBe(false);
    expect(syuEclass.isReadyPage('https://evil.example.com/ilos/main/main_form.acl')).toBe(false);
    expect(syuEclass.isReadyPage('http://lms.suwings.syu.ac.kr/ilos/main/main_form.acl')).toBe(
      false,
    );
  });

  it('달력 보기면 목록 보기를 누르고, 다음 달 컨트롤을 누른다', () => {
    const doc = load(mainPage(DECEMBER, { calendar: true }));
    const controls = createSyuEclassControls();
    const clicked: string[] = [];
    doc.querySelectorAll('a').forEach((a) => a.addEventListener('click', () => clicked.push(a.id)));

    expect(controls.hasSchedule(doc)).toBe(true);
    expect(controls.isListShown(doc)).toBe(false);
    expect(controls.showList(doc)).toBe(true);
    expect(controls.goNext(doc)).toBe(true);
    expect(clicked).toEqual(['to-list', 'next']);
  });

  it('로그인 칸이 보이면 일정이 없는 것으로 본다', () => {
    const doc = load(`<form><input type="password"></form>${mainPage(DECEMBER)}`);
    expect(createSyuEclassControls().hasSchedule(doc)).toBe(false);
  });

  it('일정 목록 틀이 없으면(로그인 전 소개 화면 등) 준비 안 된 것으로 본다', () => {
    const doc = load('<div class="main_schedule_banner">학사 일정 안내</div><a>로그인</a>');
    expect(createSyuEclassControls().hasSchedule(doc)).toBe(false);
  });

  it('PC 화면을 받도록 User-Agent를 지정한다', () => {
    expect(syuEclass.userAgent).toMatch(/Macintosh/);
  });

  it('영어 화면(Due Date·Not Submitted·MM/DD/YYYY)도 읽는다', () => {
    const { items, skipped } = extractSyuEclass(load(mainPage(DECEMBER_EN)));
    expect(skipped).toBe(0);
    expect(items).toEqual([
      expect.objectContaining({
        title: '[Team Project]가상 모델 발표자료',
        courseName: 'Virtual Management',
        section: '901-01',
        dueAt: '2026-12-06T23:59:00+09:00',
        allDay: false,
        kind: 'assignment',
      }),
      expect.objectContaining({
        title: '[Assignments]가상 성찰일지',
        dueAt: '2026-12-06T23:59:00+09:00',
        status: '미제출',
      }),
      expect.objectContaining({
        title: '[Assignments]아침 퀴즈',
        dueAt: '2026-12-15T00:30:00+09:00',
        status: '제출',
      }),
      expect.objectContaining({
        title: '[대학]가상 학기 오픈',
        dueAt: '2026-12-11T00:00:00+09:00',
        allDay: true,
        kind: 'academic',
      }),
      expect.objectContaining({
        title: '[대학]가상 기말고사',
        dueAt: '2026-12-08T00:00:00+09:00',
        allDay: true,
        kind: 'academic',
      }),
    ]);
  });

  it('영어 날짜의 잘못된 달 이름은 건너뛴다', () => {
    const html = mainPage(
      listForm(
        assignmentPair({
          title: '가짜',
          course: 'X(1)',
          txt: ['Due Date : Abc 06, 2026 PM 11:59'],
        }),
      ),
    );
    expect(extractSyuEclass(load(html))).toEqual({ items: [], skipped: 1 });
  });
});
