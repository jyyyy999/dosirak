import { useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Pressable, Text, TextInput, View } from 'react-native';
import { Card } from '@/components/ui';
import { Action } from '@/features/lunchbox/common';
import { IngredientCard, IngredientGroup } from '@/features/lunchbox/IngredientCard';
import { confirmAgent, proposeAgent, type ComposeProposal } from './api';
import { setDraft, type Draft } from './draft';
import { composeErrorMessage, composeView, EXAMPLES } from './view';

/** 말로 만들기: 요청 → 제안 미리보기(재료 카드) → 담기 / 재료 고치기 / 다시 말하기. */
export function ComposeFlow({ lunchboxId }: { lunchboxId?: number }) {
  const router = useRouter(),
    cache = useQueryClient();
  const [text, setText] = useState(''),
    [proposal, setProposal] = useState<ComposeProposal | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');

  async function run<T>(task: () => Promise<T>) {
    setBusy(true);
    setError('');
    try {
      return await task();
    } catch (e) {
      setError(composeErrorMessage(e));
      return null;
    } finally {
      setBusy(false);
    }
  }
  async function ask(message: string) {
    if (!message.trim() || busy) return;
    const result = await run(() =>
      proposeAgent({ message: message.trim(), lunchbox_id: lunchboxId ?? null }),
    );
    if (result) setProposal(result);
  }
  async function save() {
    if (!proposal?.proposal_id) return;
    const id = proposal.proposal_id;
    const dish = await run(() => confirmAgent({ proposal_id: id }));
    if (!dish) return;
    await cache.invalidateQueries();
    router.replace(`/agents/${dish.id}`);
  }
  function edit(target?: Draft['edit']) {
    if (!proposal?.proposal_id) return;
    setDraft({ proposalId: proposal.proposal_id, config: proposal.config, proposal, edit: target });
    router.push('/agents/draft');
  }

  if (proposal) {
    const view = composeView(proposal);
    const card = (c: (typeof view.cards)[number]) => (
      <IngredientCard
        iconKey={c.icon}
        category={c.category}
        displayName={c.displayName}
        summary={c.summary}
      />
    );
    return (
      <View>
        <Text>{view.name}</Text>
        <Text>{view.box}</Text>
        {view.cards.map((c) =>
          c.ingredients.length ? (
            <IngredientGroup key={c.key} card={card(c)}>
              {c.ingredients.map((child) => (
                <Pressable
                  key={child.key}
                  accessibilityRole="button"
                  accessibilityLabel={child.displayName + ' 고치기'}
                  disabled={busy}
                  onPress={() => edit({ section: child.section, index: child.index })}
                >
                  {card(child)}
                </Pressable>
              ))}
            </IngredientGroup>
          ) : (
            <View key={c.key}>{card(c)}</View>
          ),
        )}
        {view.notes.map((n) => (
          <Text key={n}>{n}</Text>
        ))}
        {view.unsupported.map((u) => (
          <Text key={u}>{u}</Text>
        ))}
        {view.canSave ? (
          <>
            <Action disabled={busy} label="이대로 담기" onPress={() => void save()} />
            <Action disabled={busy} label="재료 고치기" onPress={() => edit()} />
          </>
        ) : (
          <Text>만들 수 있는 재료가 없어요</Text>
        )}
        <Action
          disabled={busy}
          label="다시 말하기"
          onPress={() => {
            setProposal(null);
            setError('');
          }}
        />
        <Text>{error}</Text>
      </View>
    );
  }
  return (
    <Card>
      <Text>어떤 반찬이 필요해요?</Text>
      <TextInput
        accessibilityLabel="반찬 요청"
        placeholder="예: 약 먹을 시간 알려줘"
        value={text}
        onChangeText={setText}
        multiline
        maxLength={2000}
        className="rounded border border-gray-300 p-2"
      />
      {EXAMPLES.map((example) => (
        <Action
          key={example}
          disabled={busy}
          label={example}
          onPress={() => {
            setText(example);
            void ask(example);
          }}
        />
      ))}
      <Action
        disabled={busy || !text.trim()}
        label={busy ? '만드는 중' : '만들기'}
        onPress={() => void ask(text)}
      />
      <Text>{error}</Text>
    </Card>
  );
}
