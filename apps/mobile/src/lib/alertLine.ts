/** 기록 탭 '내 알림' 줄 보조 글(순수 함수). 문장은 서버(GET /agents의 summary·condition_summary)가 만든다. */

/** 첫 줄(문장)을 이 글자 수에서 자른다. 둘째 줄의 조건이 밀려 안 보이지 않게. */
export const SUMMARY_MAX = 32;

type AlertLike = {
  enabled: boolean;
  summary?: string | null;
  condition_summary?: string | null;
};

function clip(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;
}

/**
 * 첫 줄: 문장(꺼져 있으면 앞에 "꺼짐 · "). 문장을 못 만든 반찬은 "켜짐"/"꺼짐".
 * 둘째 줄: 조건이 있으면 "이럴 때만 · {조건}".
 */
export function alertSubtitle(agent: AlertLike): string {
  const state = agent.enabled ? '켜짐' : '꺼짐';
  const first = agent.summary
    ? `${agent.enabled ? '' : '꺼짐 · '}${clip(agent.summary, SUMMARY_MAX)}`
    : state;
  return agent.condition_summary ? `${first}\n이럴 때만 · ${agent.condition_summary}` : first;
}
