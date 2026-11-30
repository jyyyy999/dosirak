import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Switch, Text, View } from 'react-native';

import { colors } from '@/components/theme';
import { BottomBar, Button, Card, Chip, Field, Screen } from '@/components/ui';
import { createTransaction, errorMessage } from '@/features/api';
import { useInvalidateLedger } from '@/features/queries';
import { addDays, formatTime, seoulDateKey } from '@/lib/format';
import { validateManualTransaction, type ManualTransactionForm } from '@/lib/forms';
import { categoryEmoji, DEFAULT_CATEGORIES } from '@/lib/ledger';
import { submitOrQueue } from '@/offline/queue';

export default function ManualTransactionScreen() {
  const router = useRouter();
  const invalidate = useInvalidateLedger();
  const today = seoulDateKey(new Date());
  const [form, setForm] = useState<ManualTransactionForm>({
    amount: '',
    merchant: '',
    date: today,
    time: formatTime(new Date()),
    category: null,
    paymentMethod: '',
    memo: '',
    refund: false,
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  const set = <K extends keyof ManualTransactionForm>(key: K, value: ManualTransactionForm[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  const save = async () => {
    const result = validateManualTransaction(form);
    if (!result.ok) {
      setErrors(result.errors);
      return;
    }
    setErrors({});
    setSaving(true);
    try {
      const sent = await submitOrQueue(
        { type: 'createTransaction', body: result.value },
        `${result.value.merchant} 직접 입력`,
        () => createTransaction(result.value),
      );
      invalidate();
      if (sent.status === 'queued') {
        Alert.alert('오프라인이라 저장해 두었어요', '인터넷에 다시 연결되면 자동으로 보낼게요.');
      }
      router.back();
    } catch (e) {
      Alert.alert('저장하지 못했어요', errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Screen
      edges={['bottom']}
      footer={
        <BottomBar>
          <Button
            testID="manual-save"
            label="저장"
            className="flex-1"
            loading={saving}
            onPress={() => void save()}
          />
        </BottomBar>
      }
    >
      <Card className="gap-4">
        <Field
          label="금액"
          placeholder="0원"
          keyboardType="number-pad"
          value={form.amount}
          onChangeText={(v) => set('amount', v)}
          error={errors.amount}
          autoFocus
        />
        <Field
          label="어디서"
          placeholder="예: 학생식당"
          value={form.merchant}
          onChangeText={(v) => set('merchant', v)}
          error={errors.merchant}
        />
        <View className="flex-row items-center justify-between">
          <Text className="text-sm font-medium text-gray-500">취소·환불</Text>
          <Switch
            accessibilityLabel="취소·환불"
            value={form.refund}
            onValueChange={(v) => set('refund', v)}
            trackColor={{ true: colors.primary, false: colors.border }}
          />
        </View>
      </Card>

      <Card className="gap-3">
        <Text className="text-sm font-medium text-gray-500">카테고리</Text>
        <View className="flex-row flex-wrap gap-2">
          {DEFAULT_CATEGORIES.map((c) => (
            <Chip
              key={c}
              label={`${categoryEmoji(c)} ${c}`}
              selected={form.category === c}
              onPress={() => set('category', form.category === c ? null : c)}
            />
          ))}
        </View>
      </Card>

      <Card className="gap-4">
        <View className="flex-row gap-2">
          <Chip label="오늘" selected={form.date === today} onPress={() => set('date', today)} />
          <Chip
            label="어제"
            selected={form.date === addDays(today, -1)}
            onPress={() => set('date', addDays(today, -1))}
          />
        </View>
        <View className="flex-row gap-3">
          <View className="flex-1">
            <Field
              label="날짜"
              placeholder="YYYY-MM-DD"
              value={form.date}
              onChangeText={(v) => set('date', v)}
              error={errors.date}
            />
          </View>
          <View className="w-28">
            <Field
              label="시간"
              placeholder="HH:MM"
              value={form.time}
              onChangeText={(v) => set('time', v)}
              error={errors.time}
            />
          </View>
        </View>
        <Field
          label="결제수단 (선택)"
          placeholder="예: 체크카드"
          value={form.paymentMethod}
          onChangeText={(v) => set('paymentMethod', v)}
        />
        <Field label="메모 (선택)" value={form.memo} onChangeText={(v) => set('memo', v)} />
      </Card>
    </Screen>
  );
}
