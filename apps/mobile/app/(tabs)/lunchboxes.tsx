import { useRouter } from 'expo-router';
import Storage from '@react-native-async-storage/async-storage';
import { useState, useEffect } from 'react';
import { Alert, Text, TextInput, View } from 'react-native';
import { apiFetch, type Schemas } from '@/api/client';
import { Card, Screen, Header, Button } from '@/components/ui';
import { Action, message, useBoxes } from '@/features/lunchbox/common';
import { move, type Box } from '@/features/lunchbox/catalog';
import { CategoryIcon, IconPicker } from '@/features/lunchbox/FriendlyControls';

export default function Lunchboxes() {
  const boxes = useBoxes(),
    router = useRouter();
  const [edit, setEdit] = useState<{ id?: number; name: string; icon: string } | null>(null);
  const [moving, setMoving] = useState<number | null>(null);
  const [ordering, setOrdering] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [guide, setGuide] = useState<number | null>(null);
  useEffect(() => {
    let live = true;
    Storage.getItem('lunchbox-guide-v1')
      .then((seen) => {
        if (live && !seen) setGuide(0);
      })
      .catch(() => {
        if (live) setGuide(0);
      });
    return () => {
      live = false;
    };
  }, []);
  async function change(path: string, method: string, json?: unknown) {
    setBusy(true);
    try {
      await apiFetch(path, { method, json });
      setEdit(null);
      setMoving(null);
      setOrdering(null);
      await boxes.refetch();
    } catch (e) {
      Alert.alert(message(e));
    } finally {
      setBusy(false);
    }
  }
  function choose(box: Box, index: number) {
    if (moving !== null)
      void change('/agents/' + moving + '/move', 'POST', {
        lunchbox_id: box.id,
      } satisfies Schemas['Move']);
    else if (ordering !== null)
      void change('/lunchboxes/reorder', 'POST', {
        ids: move(
          (boxes.data ?? []).map((b) => b.id),
          ordering,
          index,
        ),
      } satisfies Schemas['Order']);
    else setEdit(box);
  }
  return (
    <Screen>
      <Header title="도시락" />
      {guide !== null && (
        <Card className="gap-4">
          <Text className="text-base font-semibold text-blue-700">
            도시락 시작하기 · {guide + 1}/3
          </Text>
          <Text className="text-xl font-bold">
            {
              [
                '도시락은 관련된 일을 담는 묶음이에요.',
                '반찬은 도시락이 챙겨줄 할 일 하나예요.',
                '원하는 일을 말로 만들거나 레시피로 시작해요.',
              ][guide]
            }
          </Text>
          <Button
            label={guide === 2 ? '시작하기' : '다음'}
            onPress={() => {
              if (guide === 2) {
                setGuide(null);
                void Storage.setItem('lunchbox-guide-v1', '1').catch(() => {});
              } else setGuide(guide + 1);
            }}
          />
        </Card>
      )}
      {boxes.isPending && <Text>불러오는 중</Text>}
      {boxes.error && (
        <Card>
          <Text>도시락을 불러오지 못했어요.</Text>
          <Button label="다시 불러오기" onPress={() => void boxes.refetch()} />
        </Card>
      )}
      {(moving !== null || ordering !== null) && (
        <View>
          <Text>
            {moving !== null ? '옮길 도시락을 고르세요' : '옮길 위치의 도시락을 고르세요'}
          </Text>
          <Action
            label="취소"
            onPress={() => {
              setMoving(null);
              setOrdering(null);
            }}
          />
        </View>
      )}
      {boxes.data?.length === 0 && (
        <Button
          label="말로 만들기"
          onPress={() => router.push({ pathname: '/recipes', params: { talk: '1' } })}
        />
      )}
      {boxes.data?.map((box, index) => (
        <Card key={box.id}>
          <Action
            disabled={busy}
            icon={<CategoryIcon iconKey={box.icon} />}
            label={box.name}
            onPress={() => choose(box, index)}
            onLongPress={() => setOrdering(index)}
          />
          {!box.agents?.length && (
            <Button
              label="말로 만들기"
              onPress={() =>
                router.push({ pathname: '/recipes', params: { talk: '1', box: String(box.id) } })
              }
            />
          )}
          <View className="flex-row flex-wrap">
            {box.agents?.map((a) => (
              <View key={a.id} className="w-1/2 p-2">
                <Action
                  label={a.name}
                  onPress={() => router.push(`/agents/${a.id}`)}
                  onLongPress={() => setMoving(a.id)}
                />
                <Text>
                  재료 {a.ingredient_count}개 · 오늘 {a.today_count}건
                </Text>
              </View>
            ))}
            <Action label="반찬 담기" onPress={() => router.push('/recipes')} />
          </View>
        </Card>
      ))}
      {boxes.data && (
        <Action label="도시락 추가" onPress={() => setEdit({ name: '', icon: 'basket' })} />
      )}
      {edit && (
        <Card>
          <TextInput
            accessibilityLabel="이름"
            placeholder="이름"
            value={edit.name}
            onChangeText={(name) => setEdit({ ...edit, name })}
          />
          <IconPicker value={edit.icon} onChange={(icon) => setEdit({ ...edit, icon })} />
          <Action
            label="저장"
            disabled={busy || !edit.name.trim() || !edit.icon.trim()}
            onPress={() =>
              void change(
                edit.id ? '/lunchboxes/' + edit.id : '/lunchboxes',
                edit.id ? 'PATCH' : 'POST',
                { name: edit.name.trim(), icon: edit.icon.trim() } satisfies Schemas['BoxCreate'],
              )
            }
          />
          {edit.id && (
            <Action
              label="도시락 삭제"
              onPress={() =>
                Alert.alert('도시락을 삭제할까요?', '반찬은 기본 도시락으로 옮겨요.', [
                  { text: '취소' },
                  { text: '삭제', onPress: () => void change('/lunchboxes/' + edit.id, 'DELETE') },
                ])
              }
            />
          )}
          <Action label="취소" onPress={() => setEdit(null)} />
        </Card>
      )}
      <Action label="내 반찬" onPress={() => router.push('/agents')} />
    </Screen>
  );
}
