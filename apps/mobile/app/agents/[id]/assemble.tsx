import { displayCopy } from '@/features/lunchbox/catalog';
import { useQueryClient } from '@tanstack/react-query';
import { Stack, useRouter, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Alert, Modal, ScrollView, Text, View, Pressable } from 'react-native';
import { apiFetch, ApiError, type Schemas } from '@/api/client';
import { Screen, Card } from '@/components/ui';
import { useAgent, useBlocks } from '@/features/queries';
import type { AgentConfig, AgentDetail, StepSpec } from '@/features/types';
import { ConfigField } from '@/features/lunchbox/Form';
import { Action, message } from '@/features/lunchbox/common';
import { icon, summary, insert, move, type Ingredient } from '@/features/lunchbox/catalog';
type Section = 'steps' | 'outputs';
type Position = { section: Section; index: number };
type Preview = Schemas['Preview'];

export default function Assembly() {
  const { id } = useLocalSearchParams<{ id: string }>(),
    agent = useAgent(Number(id));
  const metadata = useBlocks();
  return (
    <Screen>
      <Stack.Screen options={{ title: agent.data?.name ?? '반찬 조립' }} />
      {agent.error || metadata.error ? (
        <Text>{message(agent.error ?? metadata.error)}</Text>
      ) : agent.data?.config && agent.data.current_version != null && metadata.data?.length ? (
        <Editor
          key={id + '-' + agent.data.current_version}
          agent={agent.data}
          ingredients={metadata.data}
          reload={() => agent.refetch()}
        />
      ) : (
        <Text>
          {agent.isPending || metadata.isPending
            ? '불러오는 중'
            : !agent.data?.config || agent.data.current_version == null
              ? '저장된 반찬 설정이 없어요'
              : '사용할 수 있는 재료가 없어요'}
        </Text>
      )}
    </Screen>
  );
}
function Editor({
  agent,
  ingredients,
  reload,
}: {
  agent: AgentDetail;
  ingredients: Ingredient[];
  reload: () => Promise<unknown>;
}) {
  const router = useRouter(),
    cache = useQueryClient(),
    [config, setConfig] = useState<AgentConfig>(agent.config!);
  const [validated, setValidated] = useState<{ config: AgentConfig; preview: Preview } | null>(
      null,
    ),
    [notice, setNotice] = useState(''),
    [busy, setBusy] = useState(false);
  const [sheet, setSheet] = useState<'drawer' | 'edit' | 'preview' | null>(null),
    [pos, position] = useState<Position>({ section: 'steps', index: 0 }),
    [moving, setMoving] = useState<Position | null>(null);
  const touch = useRef(0),
    swiped = useRef(false);
  const path = '/agents/' + agent.id + '/config',
    preview = validated?.config === config ? validated.preview : null;
  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      apiFetch<Preview>(path + '/validate', {
        method: 'POST',
        json: { config } satisfies Schemas['DirectConfig'],
      })
        .then((p) => {
          if (live) {
            setValidated({ config, preview: p });
            setNotice('');
          }
        })
        .catch((e) => {
          if (live) setNotice(message(e));
        });
    }, 300);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [config, path]);
  function update(section: Section, items: StepSpec[]) {
    setConfig({ ...config, [section]: items });
  }
  function at(target: Position) {
    if (moving) {
      if (moving.section === target.section) {
        const items = config[target.section] ?? [];
        update(
          target.section,
          move(items, moving.index, target.index > moving.index ? target.index - 1 : target.index),
        );
      }
      setMoving(null);
      return;
    }
    position(target);
    setSheet('drawer');
  }
  async function save() {
    if (!preview?.ok || busy || agent.current_version == null) return;
    setBusy(true);
    try {
      await apiFetch(path, {
        method: 'PUT',
        json: { config, base_version: agent.current_version } satisfies Schemas['DirectSave'],
      });
      await cache.invalidateQueries();
      await reload();
      setSheet(null);
    } catch (e) {
      setSheet(null);
      if (e instanceof ApiError && e.status === 409) {
        Alert.alert('다른 곳에서 바뀌었어요, 새로 불러올게요');
        await reload();
      } else setNotice(message(e));
    } finally {
      setBusy(false);
    }
  }
  const active = config[pos.section]?.[pos.index],
    meta = ingredients.find((m) => m.name === active?.block);
  const fields = (config.collections ?? [])
    .filter((c) => !active?.config?.collection || c.key === active.config.collection)
    .flatMap((c) => c.fields.filter((f) => !f.hidden))
    .filter((f, i, all) => all.findIndex((other) => other.key === f.key) === i);
  return (
    <>
      <Action
        label="말로 바꾸기"
        onPress={() => {
          const open = () => router.push(`/agents/${agent.id}/edit`);
          if (config !== agent.config)
            Alert.alert('작성 중인 변경을 버릴까요?', '', [
              { text: '취소' },
              {
                text: '계속',
                onPress: () => {
                  setConfig(agent.config!);
                  open();
                },
              },
            ]);
          else open();
        }}
      />
      {moving && <Text>같은 줄에서 옮길 위치의 +를 누르세요</Text>}
      {(['steps', 'outputs'] as const).map((section) => {
        const items = config[section] ?? [];
        return (
          <View key={section}>
            <Text>{section === 'steps' ? '재료' : '출력'}</Text>
            {items.map((step, index) => {
              const item = ingredients.find((m) => m.name === step.block),
                errors = preview?.errors.filter((e) =>
                  e.path.startsWith(section + '[' + index + ']'),
                );
              return (
                <View key={index}>
                  <Action label="＋" onPress={() => at({ section, index })} />
                  <Text className="text-center">│</Text>
                  <Pressable
                    onTouchStart={(e) => {
                      touch.current = e.nativeEvent.pageX;
                      swiped.current = false;
                    }}
                    onTouchEnd={(e) => {
                      if (Math.abs(e.nativeEvent.pageX - touch.current) > 65) {
                        swiped.current = true;
                        update(
                          section,
                          items.filter((_, i) => i !== index),
                        );
                      }
                    }}
                    onLongPress={() => setMoving({ section, index })}
                    onPress={() => {
                      if (!swiped.current) {
                        position({ section, index });
                        setSheet('edit');
                      }
                    }}
                  >
                    <Card>
                      <Text>
                        {icon(item?.icon ?? '')} {item?.category} · {item?.display_name}
                      </Text>
                      <Text>{summary(step, item, config.collections)}</Text>
                      {errors?.map((e, i) => (
                        <Text key={i} style={{ color: 'red' }}>
                          {e.message}
                        </Text>
                      ))}
                    </Card>
                  </Pressable>
                </View>
              );
            })}
            <Action label="＋" onPress={() => at({ section, index: items.length })} />
          </View>
        );
      })}
      <Text>{notice}</Text>
      {preview?.errors
        .filter((e) => !/^(steps|outputs)\[\d+\]/.test(e.path))
        .map((e, i) => (
          <Text key={i} style={{ color: 'red' }}>
            {e.message}
          </Text>
        ))}
      <Action
        label="저장"
        disabled={!preview?.ok || !preview.diff_summary.length}
        onPress={() => setSheet('preview')}
      />
      <Modal
        visible={sheet !== null}
        presentationStyle="pageSheet"
        onRequestClose={() => {
          if (!busy) setSheet(null);
        }}
      >
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 24 }}>
          <Action disabled={busy} label="닫기" onPress={() => setSheet(null)} />
          {sheet === 'drawer' &&
            ['기록', '언제', '조건', '동작', '출력'].map((cat) => (
              <View key={cat}>
                <Text>{cat}</Text>
                {ingredients
                  .filter((m) => m.category === cat)
                  .map((m) => (
                    <Action
                      key={m.name}
                      label={icon(m.icon) + ' ' + m.display_name}
                      onPress={() => {
                        update(
                          pos.section,
                          insert(config[pos.section] ?? [], pos.index, {
                            block: m.name,
                            config: {},
                          }),
                        );
                        setSheet(null);
                      }}
                    />
                  ))}
              </View>
            ))}
          {sheet === 'edit' && active && meta && (
            <>
              <Text>{meta.display_name}</Text>
              <ConfigField
                meta={meta}
                path=""
                schema={meta.config_schema}
                fields={fields.map((f) => ({ key: f.key, label: f.label ?? f.key }))}
                value={active.config}
                onChange={(v) =>
                  update(
                    pos.section,
                    (config[pos.section] ?? []).map((s, i) =>
                      i === pos.index ? { ...s, config: v as Record<string, unknown> } : s,
                    ),
                  )
                }
              />
            </>
          )}
          {sheet === 'preview' && (
            <>
              <Text>변경 미리보기</Text>
              {preview?.diff_summary.map((line, i) => (
                <Text key={i}>{displayCopy(line)}</Text>
              ))}
              <Action disabled={busy} label="확인" onPress={() => void save()} />
            </>
          )}
        </ScrollView>
      </Modal>
    </>
  );
}
