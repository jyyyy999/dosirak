import { useEffect, useState } from 'react';
import { Text } from 'react-native';
import { apiFetch } from '@/api/client';
import { Button, Card, CardTitle } from '@/components/ui';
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
    <Card className="gap-2">
      <CardTitle title="이렇게 동작해요" />
      {!current ? (
        <Text>앞으로 일어날 일을 확인하고 있어요.</Text>
      ) : current.data ? (
        <>
          {current.data.assumed_record && (
            <Text className="text-base font-bold text-blue-700">기록이 생기면 이렇게 돼요</Text>
          )}
          {current.data.events.length ? (
            current.data.events.map((event, i) => (
              <Text className="text-lg" key={i}>
                {event.text}
              </Text>
            ))
          ) : (
            <Text>예정된 일이 없어요.</Text>
          )}
        </>
      ) : (
        <>
          <Text>앞으로 일어날 일을 불러오지 못했어요.</Text>
          <Button
            variant="secondary"
            label="미리보기 다시 불러오기"
            onPress={() => {
              setResult(undefined);
              again(retry + 1);
            }}
          />
        </>
      )}
    </Card>
  );
}
