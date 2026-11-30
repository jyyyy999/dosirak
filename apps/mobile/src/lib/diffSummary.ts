/**
 * 편집기 diff_summary 한 줄을 변경 전/후 카드 데이터로 나눈다.
 *
 * 서버(backend/app/editor/summary.py) 형식 예:
 *   "주간 리포트: 일요일 21시 → 매일 21시"
 *   "예산 알림 · 월 예산: 500,000원 → 400,000원"
 *   "블록 추가: 월간 리포트"
 */
export type DiffCard = {
  key: string;
  label: string;
  before: string | null;
  after: string | null;
  /** 전/후로 나눌 수 없는 줄은 원문 그대로 */
  text: string;
};

const ARROW = ' → ';

export function parseDiffLine(line: string, index = 0): DiffCard {
  const key = `${index}-${line}`;
  const colon = line.indexOf(': ');
  const label = colon >= 0 ? line.slice(0, colon).trim() : '';
  const rest = colon >= 0 ? line.slice(colon + 2) : line;
  const arrow = rest.indexOf(ARROW);
  // "실행 순서 변경: A → B → C"는 화살표가 순서를 뜻하므로 나누지 않는다.
  if (arrow >= 0 && !label.includes('순서')) {
    return {
      key,
      label: label || '변경',
      before: rest.slice(0, arrow).trim(),
      after: rest.slice(arrow + ARROW.length).trim(),
      text: line,
    };
  }
  if (/(추가|생김)$/.test(label)) {
    return { key, label, before: null, after: rest.trim(), text: line };
  }
  if (/(삭제|제거)$/.test(label)) {
    return { key, label, before: rest.trim(), after: null, text: line };
  }
  return { key, label, before: null, after: null, text: line };
}

export function parseDiffSummary(lines: string[]): DiffCard[] {
  return lines.map((line, i) => parseDiffLine(line, i));
}
