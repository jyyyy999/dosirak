/**
 * 학교 사이트 가져오기(X1) 공용 타입.
 *
 * 사용자가 앱 안 웹뷰에서 학교 사이트에 직접 로그인하면, 기기에서 자기 화면의 일정 목록을 읽어
 * 확인한 뒤 저장한다. 비밀번호·쿠키·세션은 읽지도, 서버로 보내지도 않는다.
 */

export type ImportKind = 'assignment' | 'academic';
export type ImportStatus = '제출' | '미제출';

/** 과제 상세 화면의 종류. 서버 Assignment.kind와 같다. */
export type DetailKind = 'report' | 'project' | 'exam';

export type DetailField = { label: string; value: string };

/**
 * 과제 상세 화면에서 읽은 내용(X2). 사용자가 낸 답안("제출일시" 아래)은 담지 않는다.
 * 첨부는 파일 이름만 담고 파일은 받지 않는다.
 */
export type ImportDetail = {
  kind: DetailKind;
  /** 최대 12개, 값은 200자까지. 아는 라벨은 한국어 표준 라벨(배점·제출방식 …)로 바꾼다. */
  fields: DetailField[];
  /** 과제 설명. 줄바꿈 유지, 최대 4000자 */
  description: string;
  attachments: string[];
  /** Asia/Seoul ISO 8601. 제출했으면 있다. */
  submittedAt?: string;
};

export type ImportItem = {
  title: string;
  courseName?: string;
  section?: string;
  /** Asia/Seoul ISO 8601(예: 2026-12-06T23:59:00+09:00). allDay면 그날 00:00. */
  dueAt: string;
  allDay: boolean;
  status?: ImportStatus;
  kind: ImportKind;
  /** 읽은 목록 페이지(0 = 처음 화면의 달). 상세는 0인 과제만 읽는다. */
  page?: number;
  /** 그 페이지에서 몇 번째 과제 링크인가(0부터). 상세 화면을 열 때 쓴다. */
  linkIndex?: number;
  detail?: ImportDetail;
};

export type ExtractResult = {
  items: ImportItem[];
  /** 짝이 맞지 않거나 날짜를 못 읽어 건너뛴 일정 수 */
  skipped: number;
};

/** 웹뷰 페이지를 움직이는 조작. 모두 페이지 안에서 실행된다. */
export type PageControls = {
  /** 일정 영역이 보이는가(로그인 전이면 false) */
  hasSchedule(doc: Document): boolean;
  /** 목록 보기로 일정이 보이는가 */
  isListShown(doc: Document): boolean;
  /** 달력 보기면 목록 보기 컨트롤을 누른다. 눌렀으면 true */
  showList(doc: Document): boolean;
  /** 다음 달 컨트롤을 누른다. 컨트롤이 없으면 false */
  goNext(doc: Document): boolean;
  /** 목록이 바뀌었는지 비교할 문자열 */
  signature(doc: Document): string;
  /** 목록 내용이 다 불러와졌는가(일정 줄이 있거나 "일정 없음" 표시) */
  isLoaded(doc: Document): boolean;
  /**
   * 못 읽었을 때 원인을 찾기 위한 요약. 개수·주소 경로만 담고 일정 내용·개인정보는 넣지 않는다.
   */
  describe(doc: Document): string;
  /**
   * 목록의 index번째 과제 링크를 누른다(과목방을 거쳐 상세 화면으로 간다). 주소를 직접 만들지 않는다.
   * title이 있으면 그 링크의 제목과 맞는지 확인하고, 다르면 같은 제목의 링크를 찾는다. 못 찾으면 false.
   */
  openItem(doc: Document, index: number, title?: string): boolean;
};

/**
 * 학교별 가져오기 어댑터.
 *
 * extract와 createPageControls는 웹뷰에 소스 그대로 주입된다. 그래서 반드시
 * - 함수 선언(`function 이름() {}`)을 참조로 넣고(메서드 축약형 금지),
 * - 첫 줄에 'show source' 지시어를 두고(Hermes가 소스를 남기게),
 * - 바깥 변수·import·헬퍼를 쓰지 않는 자기 완결 함수로,
 * - 바벨이 헬퍼를 끼워 넣지 않는 문법(var, function, for, 문자열 더하기)만 쓴다.
 */
export type SchoolAdapter = {
  id: string;
  schoolName: string;
  systemName: string;
  startUrl: string;
  /** 학교 연결 끊기 때 불러 학교 쪽 세션을 끝내는 주소 */
  logoutUrl?: string;
  /**
   * 웹뷰 User-Agent. 학교 사이트가 폰이면 다른(모바일) 화면을 주는 경우, 파서가 아는 PC 화면을 받으려고 쓴다.
   */
  userAgent?: string;
  /** 읽을 페이지(달) 수. 이번 달 + 다음 달이면 2 */
  pageCount: number;
  /** 로그인 후 일정이 있는 화면에 도착했는가 */
  isReadyPage(url: string): boolean;
  extract(doc: ParentNode): ExtractResult;
  createPageControls(): PageControls;
  /** 과제 상세 화면인가(여기서만 extractDetail을 주입한다) */
  isDetailPage(url: string): boolean;
  /** 상세 화면 읽기. 웹뷰에 주입된다(위와 같은 작성 규칙). 모르는 화면이면 null. */
  extractDetail(doc: ParentNode, path: string): ImportDetail | null;
  /** 상세를 읽은 뒤 목록으로 돌아갈 주소 */
  backToList(): string;
};

/** 웹뷰 → 앱: 일정 목록 읽기 결과 */
export type ListMessage =
  | { type: 'result'; items: ImportItem[]; skipped: number; pages: number; debug?: string }
  | { type: 'not-ready' }
  | { type: 'error'; reason: string };

/** 웹뷰 → 앱: 과제 상세 읽기 결과. index = 미리보기 항목 번호, 못 읽었으면 detail은 null */
export type DetailMessage = { type: 'detail'; index: number; detail: ImportDetail | null };

export type PageMessage = ListMessage | DetailMessage;
