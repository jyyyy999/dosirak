import { useEffect, useState } from 'react';
import { apiFetch } from '@/api/client';
import { ListRow, Section } from '@/components/ios';
import type { AgentConfig } from '../types';
import type { Upcoming } from './sentence';
export function UpcomingCard({ id, config }: { id: number; config: AgentConfig }) {
  const [result, setResult] = useState<{ config: AgentConfig; data?: Upcoming }>(),
    [retry, again] = useState(0);
  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      apiFetch<Upcoming>('/agents/' + id + '/preview', { method: 'POST', json: { config } })
        .then((data) => {
          if (!Array.isArray(data?.events)) throw Error();
          if (live) setResult({ config, data });
        })
        .catch(() => {
          if (live) setResult({ config });
        });
    }, 300);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [id, config, retry]);
  const current = result?.config === config ? result : undefined;
  return (
    <Section
      header="지금 기록으로 보면"
      footer={current?.data?.assumed_record ? '기록이 생기면 이렇게 돼요' : undefined}
    >
      {!current ? (
        <ListRow title="앞으로 일어날 일을 확인하고 있어요." tone="muted" />
      ) : current.data ? (
        current.data.events.length ? (
          current.data.events.map((event, i) => (
            <ListRow key={i} title={event.text} titleLines={3} />
          ))
        ) : (
          <ListRow title="예정된 일이 없어요." tone="muted" />
        )
      ) : (
        <ListRow
          title="미리보기 다시 불러오기"
          subtitle="앞으로 일어날 일을 불러오지 못했어요."
          tone="accent"
          onPress={() => {
            setResult(undefined);
            again(retry + 1);
          }}
        />
      )}
    </Section>
  );
}
