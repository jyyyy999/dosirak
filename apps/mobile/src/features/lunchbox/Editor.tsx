import { useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Alert, Modal, ScrollView, Text, View, Pressable } from 'react-native';
import { apiFetch, ApiError, type Schemas } from '@/api/client';
import { useCollections } from '@/features/collections/queries';
import { confirmAgent, validateDraft } from '@/features/compose/api';
import { composeErrorMessage } from '@/features/compose/view';
import { setDraft, type Draft } from '@/features/compose/draft';
import type { AgentConfig, AgentDetail, StepSpec } from '@/features/types';
import { ConfigField } from './Form';
import { Action, message } from './common';
import {
  displayCopy,
  groupIngredients,
  icon,
  inputSummary,
  insert,
  move,
  summary,
  type Ingredient,
} from './catalog';
import { IngredientCard, IngredientGroup } from './IngredientCard';
type Section = 'steps' | 'outputs';
type Position = { section: Section; index: number };
type Preview = Schemas['Preview'];
export type EditorMode =
  | { kind: 'agent'; agent: AgentDetail; reload: () => Promise<unknown> }
  | { kind: 'draft'; draft: Draft };

/** 반찬 조립 화면. 저장된 반찬(agent)과 말로 만든 확정 전 초안(draft)을 같은 화면으로 고친다. */
export function Editor({ mode, ingredients }: { mode: EditorMode; ingredients: Ingredient[] }) {
  const initial = mode.kind === 'agent' ? mode.agent.config! : mode.draft.config,
    agentId = mode.kind === 'agent' ? mode.agent.id : null;
  const router = useRouter(),
    cache = useQueryClient(),
    [config, setConfig] = useState<AgentConfig>(initial),
    stored = useCollections();
  // 설정에 없는 key는 냉장고(다른 반찬의 기록)에서 재사용한다.
  const known = useMemo(() => {
    const own = config.collections ?? [];
    const fridge = (stored.data ?? [])
      .filter((c) => c.agent_id !== agentId && !c.archived)
      .map((c) => c.spec)
      .filter((spec, i, all) => all.findIndex((o) => o.key === spec.key) === i);
    return [...own, ...fridge.filter((spec) => !own.some((o) => o.key === spec.key))];
  }, [config.collections, stored.data, agentId]);
  const labels = known.map((c) => ({
    key: c.key,
    name: c.name,
    fields: c.fields.filter((f) => !f.hidden).map((f) => ({ key: f.key, label: f.label ?? f.key })),
    summaries: c.display?.summaries,
  }));
  const [validated, setValidated] = useState<{ config: AgentConfig; preview: Preview } | null>(
      null,
    ),
    [notice, setNotice] = useState(''),
    [busy, setBusy] = useState(false);
  const initialEdit = mode.kind === 'draft' ? mode.draft.edit : undefined;
  const [sheet, setSheet] = useState<'drawer' | 'edit' | 'preview' | null>(
      initialEdit ? 'edit' : null,
    ),
    [pos, position] = useState<Position>(initialEdit ?? { section: 'steps', index: 0 }),
    [moving, setMoving] = useState<Position | null>(null);
  const touch = useRef(0),
    swiped = useRef(false);
  const preview = validated?.config === config ? validated.preview : null,
    draftId = mode.kind === 'draft' ? mode.draft.proposalId : null;
  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      (draftId === null
        ? apiFetch<Preview>('/agents/' + agentId + '/config/validate', {
            method: 'POST',
            json: { config } satisfies Schemas['DirectConfig'],
          })
        : validateDraft({
            proposal_id: draftId,
            config: config as unknown as Schemas['ComposeValidateRequest']['config'],
          })
      )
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
  }, [config, agentId, draftId]);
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
  async function put(id: number, base: number) {
    await apiFetch('/agents/' + id + '/config', {
      method: 'PUT',
      json: { config, base_version: base } satisfies Schemas['DirectSave'],
    });
  }
  async function save() {
    if (!preview?.ok || busy) return;
    setBusy(true);
    try {
      if (mode.kind === 'agent') {
        if (mode.agent.current_version == null) return;
        await put(mode.agent.id, mode.agent.current_version);
        await cache.invalidateQueries();
        await mode.reload();
        setSheet(null);
      } else {
        // 확정해서 v1을 만든 뒤, 고친 내용이 있으면 v2로 저장한다.
        const dish = await confirmAgent({ proposal_id: mode.draft.proposalId });
        if (preview.diff_summary.length) await put(dish.id, dish.current_version ?? 1);
        setDraft(null);
        await cache.invalidateQueries();
        setSheet(null);
        router.replace(`/agents/${dish.id}/assemble`);
      }
    } catch (e) {
      setSheet(null);
      if (mode.kind === 'agent' && e instanceof ApiError && e.status === 409) {
        Alert.alert('다른 곳에서 바뀌었어요, 새로 불러올게요');
        await mode.reload();
      } else setNotice(mode.kind === 'draft' ? composeErrorMessage(e) : message(e));
    } finally {
      setBusy(false);
    }
  }
  const active = config[pos.section]?.[pos.index],
    meta = ingredients.find((m) => m.name === active?.block);
  const fields = known
    .filter((c) => !active?.config?.collection || c.key === active.config.collection)
    .flatMap((c) => c.fields.filter((f) => !f.hidden))
    .filter((f, i, all) => all.findIndex((other) => other.key === f.key) === i);
  return (
    <>
      {mode.kind === 'agent' && (
        <Action
          label="말로 바꾸기"
          onPress={() => {
            const open = () => router.push(`/agents/${mode.agent.id}/edit`);
            if (config !== initial)
              Alert.alert('작성 중인 변경을 버릴까요?', '', [
                { text: '취소' },
                {
                  text: '계속',
                  onPress: () => {
                    setConfig(initial);
                    open();
                  },
                },
              ]);
            else open();
          }}
        />
      )}
      {mode.kind === 'draft' && <Text>아직 저장하지 않은 반찬이에요</Text>}
      {moving && <Text>같은 줄에서 옮길 위치의 +를 누르세요</Text>}
      {(['steps', 'outputs'] as const).map((section) => {
        const items = config[section] ?? [];
        let recordSource: unknown;
        const preceding = section === 'outputs' ? (config.steps ?? []) : [];
        const sources = [...preceding, ...items]
          .map((step) => {
            const previous = recordSource;
            if (step.block === 'llm_extract' && !('trigger' in step && step.trigger))
              recordSource = step.config?.collection;
            return previous;
          })
          .slice(preceding.length);
        function insertAt(index: number) {
          return <Action label="＋" onPress={() => at({ section, index })} />;
        }
        function errorsAt(index: number) {
          return (
            preview?.errors
              .filter((e) => e.path.startsWith(section + '[' + index + ']'))
              .map((e) => e.message) ?? []
          );
        }
        function renderIngredient(
          step: (typeof items)[number],
          index: number,
          showInsert: boolean,
        ) {
          const item = ingredients.find((m) => m.name === step.block);
          return (
            <View key={index}>
              {showInsert && insertAt(index)}
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={item ? item.display_name + ' 고치기' : undefined}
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
                <IngredientCard
                  iconKey={item?.icon}
                  category={item?.category}
                  displayName={item?.display_name}
                  summary={summary(step, item, labels, sources[index])}
                  errors={errorsAt(index)}
                />
              </Pressable>
            </View>
          );
        }
        return (
          <View key={section}>
            <Text>{section === 'steps' ? '재료' : '출력'}</Text>
            {groupIngredients(items).map(({ index, items: group }) =>
              group.length === 1 ? (
                renderIngredient(group[0]!, index, true)
              ) : (
                <View key={index}>
                  {insertAt(index)}
                  <IngredientGroup
                    card={
                      <IngredientCard
                        iconKey="microphone"
                        category="기록"
                        displayName="기록 입력"
                        summary={inputSummary(group[1]?.config?.collection, labels)}
                        errors={group.flatMap((_, offset) => errorsAt(index + offset))}
                      />
                    }
                  >
                    {group.map((step, offset) =>
                      renderIngredient(step, index + offset, offset > 0),
                    )}
                  </IngredientGroup>
                </View>
              ),
            )}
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
        label={mode.kind === 'draft' ? '담기' : '저장'}
        disabled={!preview?.ok || (mode.kind === 'agent' && !preview.diff_summary.length)}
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
              <Text>{mode.kind === 'draft' ? '처음 제안에서 바뀐 점' : '변경 미리보기'}</Text>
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
