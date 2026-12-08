/**
 * 화면 토큰(docs/design/RULES.md 토큰표). 화면·부품은 임의 hex 대신 여기 값이나
 * tailwind 이름(bg-grouped, text-secondary …)을 쓴다.
 *
 * tailwind.config.js는 Node·NativeWind가 그대로 읽어야 해서 TS를 불러오지 않고 같은 값을 적는다.
 * 두 곳이 어긋나지 않는지는 src/theme/__tests__/tokens.test.ts가 확인한다.
 */

export const palette = {
  /** 화면 배경(systemGroupedBackground) */
  grouped: '#F2F2F7',
  /** 흰 그룹 */
  surface: '#FFFFFF',
  /** 본문 글자 */
  label: '#000000',
  /** 보조 글자 */
  secondary: '#6C6C70',
  /** 섹션 머리말 글자 */
  header: '#3A3A3C',
  /** 체크 원 테두리·› 같은 옅은 표시(systemGray3) */
  tertiary: '#C7C7CC',
  /** 구분선 */
  separator: 'rgba(60,60,67,0.18)',
  /** 강조 글자 */
  accent: '#0066D6',
  /** 강조 채움 */
  accentFill: '#007AFF',
  /** 선택된 탭 캡슐 */
  accentSoft: 'rgba(0,102,214,0.10)',
  /** 마감·미제출에만 */
  danger: '#D70015',
  /** 스위치에만 */
  toggle: '#34C759',
  /** 줄을 누르는 동안 바탕(systemGray5) */
  pressed: '#E5E5EA',
  /** 값 알약(날짜·시간) */
  pill: '#E9E9EB',
  /** 떠 있는 유리 바 */
  glass: 'rgba(255,255,255,0.72)',
  /** 탭 화면 상태 표시줄 바탕(배경색 #F2F2F7 반투명) */
  statusBackdrop: 'rgba(242,242,247,0.82)',
  glassBorder: 'rgba(255,255,255,0.9)',
  /** 시트 취소 원 */
  sheetCancel: '#E9E9EB',
  /** 유리 바 그림자 */
  shadow: '#000000',
  /** 검색 칸·주소 칸 바탕(iOS tertiarySystemFill) */
  field: 'rgba(118,118,128,0.12)',
  /** 시트 뒤 어두운 막 */
  scrim: 'rgba(0,0,0,0.4)',
  /** 떠 있는 바 아래 페이드(배경색 → 투명) */
  fadeClear: 'rgba(242,242,247,0)',
} as const;

/** 글자 크기 네 단계(+ 수업 시각처럼 숫자가 핵심인 곳의 22). */
export const fontSize = {
  largeTitle: 34,
  body: 17,
  sub: 15,
  footnote: 13,
  figure: 22,
} as const;

export const radius = {
  group: 26,
  sheet: 38,
  pill: 7,
  bar: 31,
  input: 25,
  /** 설정 앱 스타일 아이콘 사각형(30pt) */
  tile: 8,
  /** 검색 칸·주소 칸 */
  field: 10,
  /** 원문 회색 상자(결제 문자) */
  box: 22,
} as const;

/**
 * 설정 앱 스타일 아이콘 사각형(왼쪽 30pt) 바탕색과 지출 분류 색 점. iOS 시스템 색에서 가져온다.
 * 강조(파랑)·마감(빨강)·스위치(초록) 의미와 겹치지 않게 빨강·초록은 넣지 않는다.
 * 이 색은 사각형·점 바탕에만 쓰고 글자색으로 쓰지 않는다.
 */
export const tile = {
  blue: '#007AFF',
  orange: '#FF9500',
  indigo: '#5856D6',
  pink: '#FF2D55',
  teal: '#30B0C7',
  purple: '#AF52DE',
  yellow: '#FFCC00',
  brown: '#A2845E',
  gray: '#8E8E93',
} as const;

export type TileColor = keyof typeof tile;

/** 분류 색 점 순서(여럿일 때 돌아가며). */
export const TILE_ORDER: readonly TileColor[] = [
  'blue',
  'orange',
  'indigo',
  'pink',
  'teal',
  'purple',
  'yellow',
  'brown',
  'gray',
];

/**
 * 수업 칸 색(시간표 칸 바탕·글자, 오늘 화면 수업 색 막대). 사각형 색(tile)과 같은 계열에서
 * 고르고, 마감(빨강)·스위치(초록)와 헷갈리지 않게 빨강·초록은 넣지 않는다.
 * fg는 옅은 bg 위에서 읽히는 진한 글자색이다(수업 칸 안에서만 글자로 쓴다).
 */
export const course = [
  { bg: '#E8F3FF', fg: '#1B64DA' },
  { bg: '#FFF4E0', fg: '#C77700' },
  { bg: '#EEEDFC', fg: '#4B49C2' },
  { bg: '#FFEAF0', fg: '#C8204A' },
  { bg: '#E5F7FA', fg: '#0A8A9F' },
  { bg: '#F3EDFF', fg: '#8A3CB8' },
] as const;

export type CourseColor = (typeof course)[number];

export const space = {
  /** 그룹 좌우 여백 */
  groupInset: 16,
  /** 섹션 머리말 좌우 */
  headerInset: 34,
  /** 줄 좌우 */
  rowInset: 18,
  /** 줄 최소 높이 */
  rowMin: 52,
  /** 왼쪽 요소가 있을 때 줄 왼쪽 여백(설정 앱) */
  rowLeftInset: 16,
  /** 왼쪽 요소 칸 폭 = 아이콘 크기. 체크 원처럼 작은 요소는 이 칸 가운데에 둔다. */
  rowIconSize: 30,
  /** 왼쪽 요소와 글자 사이 */
  rowIconGap: 14,
  /** 왼쪽 요소가 있을 때 글자 시작(구분선 시작) = 16 + 30 + 14 */
  rowLeading: 60,
  /** 섹션 사이 */
  section: 24,
  /** 손가락 터치 최소 */
  touch: 44,
} as const;

/** 떠 있는 탭 바(유리 캡슐) 치수. */
export const tabBar = {
  height: 62,
  side: 20,
  bottom: 26,
  gap: 10,
  /** 오늘 화면 입력 알약 */
  inputHeight: 50,
} as const;

export const hairline = 0.5;
