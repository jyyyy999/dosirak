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
  glassBorder: 'rgba(255,255,255,0.9)',
  /** 시트 취소 원 */
  sheetCancel: '#E9E9EB',
  /** 유리 바 그림자 */
  shadow: '#000000',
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
} as const;

export const space = {
  /** 그룹 좌우 여백 */
  groupInset: 16,
  /** 섹션 머리말 좌우 */
  headerInset: 34,
  /** 줄 좌우 */
  rowInset: 18,
  /** 줄 최소 높이 */
  rowMin: 52,
  /** 왼쪽 요소가 있을 때 본문 시작(구분선 시작) */
  rowLeading: 52,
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
