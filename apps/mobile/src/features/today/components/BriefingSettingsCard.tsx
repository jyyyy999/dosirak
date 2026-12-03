import { useState } from 'react';
import { Switch, Text, View } from 'react-native';

import { errorMessage } from '@/features/api';
import { Button, Card, CardTitle, ErrorView, Field, Loading } from '@/components/ui';

import type { TodaySettings } from '../api';
import { useSaveTodaySettings, useTodaySettings } from '../queries';
import { parseClock } from '../view';

/** 설정 > '오늘의 도시락' 알림: 아침·저녁 시각(비우면 끔), 반찬별 브리핑 합치기. */
export function BriefingSettingsCard() {
  const settings = useTodaySettings();
  return (
    <Card testID="briefing-settings">
      <CardTitle title="오늘의 도시락 알림" />
      {settings.isPending ? (
        <Loading />
      ) : settings.isError ? (
        <ErrorView error={settings.error} onRetry={() => void settings.refetch()} />
      ) : (
        <BriefingForm initial={settings.data} />
      )}
    </Card>
  );
}

function BriefingForm({ initial }: { initial: TodaySettings }) {
  const save = useSaveTodaySettings();
  const [morning, setMorning] = useState(initial.morning_briefing ?? '');
  const [evening, setEvening] = useState(initial.evening_briefing ?? '');
  const [merge, setMerge] = useState(initial.merge_briefings ?? true);

  const morningValue = parseClock(morning);
  const eveningValue = parseClock(evening);
  const invalid = morningValue === undefined || eveningValue === undefined;

  return (
    <View className="gap-3">
      <Text className="text-sm text-gray-500">
        정한 시각에 하루 한 번, 오늘 할 일을 모아 알려드려요. 비우면 보내지 않아요.
      </Text>
      <Field
        label="아침 알림"
        value={morning}
        onChangeText={setMorning}
        placeholder="08:00"
        keyboardType="numbers-and-punctuation"
        error={morningValue === undefined ? '시각은 08:00처럼 적어 주세요' : null}
      />
      <Field
        label="저녁 알림"
        value={evening}
        onChangeText={setEvening}
        placeholder="21:00"
        keyboardType="numbers-and-punctuation"
        error={eveningValue === undefined ? '시각은 21:00처럼 적어 주세요' : null}
      />
      <View className="flex-row items-center justify-between">
        <View className="flex-1 pr-3">
          <Text className="text-base font-medium text-gray-900">반찬별 브리핑 합치기</Text>
          <Text className="text-sm text-gray-500">
            끄면 반찬마다 보내던 브리핑 알림을 따로 받아요
          </Text>
        </View>
        <Switch accessibilityLabel="반찬별 브리핑 합치기" value={merge} onValueChange={setMerge} />
      </View>
      {save.isError ? (
        <Text className="text-sm text-red-500">{errorMessage(save.error)}</Text>
      ) : null}
      <Button
        testID="briefing-save"
        label={save.isSuccess && !save.isPending ? '저장했어요' : '저장'}
        small
        disabled={invalid}
        loading={save.isPending}
        onPress={() => {
          if (invalid) return;
          save.mutate({
            morning_briefing: morningValue,
            evening_briefing: eveningValue,
            merge_briefings: merge,
          });
        }}
      />
    </View>
  );
}
