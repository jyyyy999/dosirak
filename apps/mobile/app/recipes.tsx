import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Stack, useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Text, View } from 'react-native';
import { apiFetch, type Schemas } from '@/api/client';
import { Card, Screen } from '@/components/ui';
import { Action, message, useBoxes } from '@/features/lunchbox/common';
import { type Recipe } from '@/features/lunchbox/catalog';
import { CategoryIcon } from '@/features/lunchbox/FriendlyControls';
import { ComposeFlow } from '@/features/compose/ComposeFlow';
export default function Recipes() {
  const params = useLocalSearchParams<{ talk?: string; box?: string }>();
  const router = useRouter(),
    cache = useQueryClient(),
    boxes = useBoxes();
  const [key, select] = useState<string | null>(null),
    [browse, setBrowse] = useState(false),
    [talk, setTalk] = useState(params.talk === '1'),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const recipes = useQuery({
    queryKey: ['recipes'],
    queryFn: () => apiFetch<Recipe[]>('/recipes'),
    enabled: browse,
    retry: false,
  });
  async function cook(id: number) {
    setBusy(true);
    setError('');
    try {
      const dish = await apiFetch<Schemas['AgentDetail']>(
        key ? '/recipes/' + encodeURIComponent(key) + '/cook' : '/agents',
        {
          method: 'POST',
          json: key
            ? ({ lunchbox_id: id } satisfies Schemas['Cook'])
            : ({
                lunchbox_id: id,
                config: { name: '새 반찬', steps: [], outputs: [], triggers: [] },
              } satisfies Schemas['AgentCreate']),
        },
      );
      await cache.invalidateQueries();
      router.replace(`/agents/${dish.id}`);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Screen>
      <Stack.Screen options={{ title: '반찬 담기' }} />
      {talk ? (
        <ComposeFlow lunchboxId={params.box ? Number(params.box) : undefined} />
      ) : key !== null ? (
        <Card>
          <Text>도시락 선택</Text>
          {boxes.error && <Text>{message(boxes.error)}</Text>}
          {boxes.data?.map((b) => (
            <Action key={b.id} disabled={busy} label={b.name} onPress={() => void cook(b.id)} />
          ))}
          <Action label="다시 고르기" onPress={() => select(null)} />
        </Card>
      ) : browse ? (
        <>
          <Text>레시피</Text>
          {recipes.error && <Text>{message(recipes.error)}</Text>}
          {recipes.data?.map((r) => (
            <Card key={r.key}>
              <Text>{r.name}</Text>
              <Text>{r.description}</Text>
              <View
                accessible
                accessibilityLabel={r.ingredients.map((i) => i.display_name).join(', ')}
                className="flex-row flex-wrap gap-2"
              >
                {r.ingredients.map((i, n) => (
                  <CategoryIcon key={n} iconKey={i.icon} />
                ))}
              </View>
              <Action label="이 레시피로 반찬 만들기" onPress={() => select(r.key)} />
            </Card>
          ))}
        </>
      ) : (
        <>
          <Action label="말로 만들기" onPress={() => setTalk(true)} />
          <Action label="빈 반찬으로 시작" onPress={() => select('')} />
          <Action label="레시피에서 고르기" onPress={() => setBrowse(true)} />
        </>
      )}
      <Text>{error}</Text>
    </Screen>
  );
}
