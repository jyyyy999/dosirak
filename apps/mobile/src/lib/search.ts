/** 목록 검색: 공백·대소문자를 무시하고 글자가 들어 있는지 본다. 빈 검색어는 모두 통과. */
export function matchesQuery(text: string, query: string): boolean {
  const q = query.replace(/\s+/g, '').toLowerCase();
  if (!q) return true;
  return text.replace(/\s+/g, '').toLowerCase().includes(q);
}
