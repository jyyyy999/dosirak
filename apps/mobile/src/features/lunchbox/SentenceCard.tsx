import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Alert, Modal, Text, View, ScrollView } from 'react-native';
import { apiFetch, ApiError, type Schemas } from '@/api/client';
import { ListRow, Section } from '@/components/ios';
import { palette, radius, space } from '@/theme';
import { useCollections } from '../collections/queries';
import { useBlocks } from '../queries';
import type { AgentDetail, AgentConfig } from '../types';
import { Sheet } from './FriendlyControls';
import { SlotPicker } from './SlotPicker';
import {
  localSentence,
  readPath,
  replaceAt,
  SLOT_GROUP_TITLE,
  slotGroup,
  type Blank,
  type Sentence,
} from './sentence';
import { slotLabel, friendly, timingWord } from './slots';
import { UpcomingCard } from './UpcomingCard';
export function SentenceCard({
  agent,
  onAdvanced,
  reload,
}: {
  agent: AgentDetail;
  onAdvanced: () => void;
  reload: () => Promise<unknown>;
}) {
  const id = agent.id,
    initial = agent.config!;
  const [config, setConfig] = useState(initial),
    [edit, setEdit] = useState<{ part: Blank; initial: unknown; value: unknown } | null>(null),
    [busy, setBusy] = useState(false),
    [review, setReview] = useState<string[] | null>(null),
    [failure, setFailure] = useState(''),
    [invalid, setInvalid] = useState<Blank | null>(null),
    [fireFailed, setFireFailed] = useState(false);
  const cache = useQueryClient(),
    blocks = useBlocks(),
    fridge = useCollections();
  const sentence = useQuery({
    queryKey: ['sentence', id, agent.current_version],
    queryFn: async () => {
      const data = await apiFetch<Sentence>('/agents/' + id + '/sentence');
      if (!Array.isArray(data?.parts)) throw Error();
      return data;
    },
    retry: false,
  });
  const parts = (sentence.data ?? localSentence(initial, blocks.data ?? [])).parts;
  const collections = [
    ...(config.collections ?? []),
    ...(fridge.data ?? []).filter((c) => !c.archived).map((c) => c.spec),
  ].filter((c, i, all) => all.findIndex((other) => other.key === c.key) === i);
  function choices(part: Blank) {
    const owner = readPath(config, part.path.slice(0, -1)) as { collection?: string } | undefined;
    const available = collections.filter((c) => !owner?.collection || owner.collection === c.key);
    const fields = available
      .flatMap((c) =>
        c.fields
          .filter((f) => !f.hidden)
          .map((f, i) => ({ value: f.key, label: f.label ?? '기록 항목 ' + (i + 1) })),
      )
      .filter((f, i, all) => all.findIndex((o) => o.value === f.value) === i);
    let options = part.slot.options;
    if (!options && part.slot.kind === 'field') options = fields;
    if (!options && part.slot.kind === 'collection')
      options = collections.map((c) => ({ value: c.key, label: c.name }));
    return { slot: { ...part.slot, options }, fields };
  }
  function label(part: Blank, v: unknown) {
    const { slot, fields } = choices(part);
    return slotLabel(slot, v).replace(
      /\{([^{}]+)\}/g,
      (_, key) => '{' + (fields.find((f) => f.value === key)?.label ?? '기록 항목') + '}',
    );
  }
  const dirty = JSON.stringify(config) !== JSON.stringify(initial);
  const staged = edit && JSON.stringify(edit.initial) !== JSON.stringify(edit.value);
  function openBlank(part: Blank) {
    const v = readPath(config, part.path) ?? part.value;
    setEdit({ part, initial: v, value: v });
  }
  async function inspect() {
    setBusy(true);
    setFailure('');
    setInvalid(null);
    try {
      const p = await apiFetch<Schemas['Preview']>('/agents/' + id + '/config/validate', {
        method: 'POST',
        json: { config },
      });
      if (!p.ok) {
        const issue = p.errors[0];
        const blank = parts.find(
          (part): part is Blank =>
            'slot' in part && issue?.path.replace(/\[(\d+)\]/g, '.$1') === part.path.join('.'),
        );
        setInvalid(blank ?? null);
        setFailure(
          (blank ? blank.slot.title + ' · ' : '') +
            (friendly(issue?.message) ?? '설정에 맞지 않는 값이 있어요.'),
        );

        return;
      }
      const changes = parts.flatMap((part) => {
        if (!('slot' in part)) return [];
        const before = readPath(initial, part.path) ?? part.value,
          after = readPath(config, part.path) ?? part.value;
        return JSON.stringify(before) === JSON.stringify(after)
          ? []
          : [part.slot.title + ' · ' + label(part, before) + ' → ' + label(part, after)];
      });
      setReview(
        changes.length ? changes : p.diff_summary.map((s) => friendly(s) ?? '반찬 설정 변경'),
      );
    } catch {
      setFailure('변경 내용을 확인하지 못했어요. 다시 확인해 주세요.');
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    setBusy(true);
    try {
      await apiFetch('/agents/' + id + '/config', {
        method: 'PUT',
        json: { config, base_version: agent.current_version },
      });
      setReview(null);
      await cache.invalidateQueries();
      await reload();
    } catch (e) {
      setReview(null);
      if (e instanceof ApiError && e.status === 409) {
        Alert.alert('다른 곳에서 설정이 바뀌었어요', '최신 설정을 불러온 뒤 다시 고쳐 주세요.', [
          { text: '최신 설정 불러오기', onPress: () => void reload() },
        ]);
      } else setFailure('반찬을 저장하지 못했어요. 다시 확인해 주세요.');
    } finally {
      setBusy(false);
    }
  }
  async function fire() {
    setBusy(true);
    setFireFailed(false);
    try {
      await apiFetch('/agents/' + id + '/test-fire', { method: 'POST', json: { config } });
      Alert.alert('시험 발송을 요청했어요');
    } catch {
      setFireFailed(true);
    } finally {
      setBusy(false);
    }
  }
  const blanks = parts.filter((part): part is Blank => 'slot' in part);
  // 문장 전체(시작·조건처럼 빈칸이 아닌 말도 있다)는 맨 위 꼬리말로 읽어 준다.
  const plain = parts
    .map((part) =>
      'text' in part ? part.text : label(part, readPath(config, part.path) ?? part.value),
    )
    .join('')
    .trim();
  return (
    <>
      {plain ? (
        <Text
          testID="sentence-summary"
          className="pb-3 text-footnote text-secondary"
          style={{ paddingHorizontal: space.headerInset }}
        >
          {plain}
        </Text>
      ) : null}
      {blanks.length === 0 ? (
        <Section>
          <ListRow title="아직 정한 일이 없어요." tone="muted" />
        </Section>
      ) : (
        (['when', 'only', 'do'] as const).map((group) => {
          const rows = blanks.filter((part) => slotGroup(config, part.path) === group);
          return rows.length ? (
            <Section key={group} header={SLOT_GROUP_TITLE[group]}>
              {rows.map((part) => (
                <ListRow
                  key={part.path.join('.')}
                  title={part.slot.title}
                  accessibilityLabel={part.slot.title + ' 고치기'}
                  right={
                    <Text
                      className="flex-shrink text-right text-body text-secondary"
                      numberOfLines={2}
                      style={{ fontVariant: ['tabular-nums'] }}
                    >
                      {label(part, readPath(config, part.path) ?? part.value)}
                    </Text>
                  }
                  onPress={() => openBlank(part)}
                />
              ))}
            </Section>
          ) : null;
        })
      )}
      {sentence.isError ? (
        <Section footer="서버 문장을 불러오지 못해 저장된 재료 설정을 보여드려요.">
          <ListRow
            title="문장 다시 불러오기"
            tone="accent"
            onPress={() => void sentence.refetch()}
          />
        </Section>
      ) : null}
      <UpcomingCard
        id={id}
        config={staged && edit ? replaceAt(config, edit.part.path, edit.value) : config}
      />
      {failure ? (
        <Section footer={failure}>
          <ListRow
            title="고치기"
            tone="accent"
            onPress={() => (invalid ? openBlank(invalid) : onAdvanced())}
          />
        </Section>
      ) : null}
      <Section footer={fireFailed ? '시험 알림을 보내지 못했어요. 다시 보내 주세요.' : undefined}>
        <ListRow
          title={dirty ? '변경 요약 확인' : '저장됨'}
          tone={dirty ? 'accent' : 'muted'}
          bold={dirty}
          disabled={!dirty || busy}
          onPress={() => void inspect()}
        />
        <ListRow
          title="지금 한 번 보내보기"
          tone="accent"
          disabled={busy}
          onPress={() => void fire()}
        />
        <ListRow title="재료로 자세히 보기" onPress={onAdvanced} />
      </Section>
      {edit && (
        <Sheet
          title={edit.part.slot.title}
          dirty={!!staged}
          onClose={() => setEdit(null)}
          onSave={() => {
            setFailure('');
            setInvalid(null);
            setConfig(replaceAt<AgentConfig>(config, edit.part.path, edit.value));
            setEdit(null);
          }}
        >
          <Text>{edit.part.slot.description ?? '원하는 값을 골라 주세요.'}</Text>
          <SlotPicker
            {...choices(edit.part)}
            timing={timingWord(edit.part.path)}
            value={edit.value}
            onChange={(value) => setEdit({ ...edit, value })}
          />
        </Sheet>
      )}
      {review && (
        <Modal
          transparent
          animationType="slide"
          onRequestClose={() => {
            if (!busy) setReview(null);
          }}
        >
          <View className="flex-1 justify-end" style={{ backgroundColor: palette.scrim }}>
            <View
              className="bg-grouped pb-8 pt-5"
              style={{ borderTopLeftRadius: radius.sheet, borderTopRightRadius: radius.sheet }}
            >
              <Text
                accessibilityRole="header"
                className="mb-3 text-center text-body font-semibold text-label"
              >
                저장하면 이렇게 바뀌어요
              </Text>
              <ScrollView style={{ maxHeight: 280 }}>
                <Section>
                  {review.map((s, i) => (
                    <ListRow key={i} title={s} titleLines={3} />
                  ))}
                </Section>
              </ScrollView>
              <Section footer="저장하면 새 버전이 생기고, 이전 버전으로 되돌릴 수 있어요.">
                <ListRow
                  title="확인하고 저장"
                  tone="accent"
                  bold
                  disabled={busy}
                  onPress={() => void save()}
                />
                <ListRow
                  title="계속 고치기"
                  tone="accent"
                  disabled={busy}
                  onPress={() => setReview(null)}
                />
              </Section>
            </View>
          </View>
        </Modal>
      )}
    </>
  );
}
