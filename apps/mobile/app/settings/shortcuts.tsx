import * as Linking from 'expo-linking';
import { Alert, Text, View } from 'react-native';

import { Banner, Button, Card, CardTitle, Screen } from '@/components/ui';

const PASTE_URL = 'dosirak://ledger/paste?text=';

const IOS_STEPS = [
  '단축어 앱 → 아래 "자동화" 탭 → "새로운 자동화"를 눌러요.',
  '"메시지"를 고르고, "메시지 내용에 포함"에 "승인"을 적어요. (카드사 발신번호로 좁혀도 돼요)',
  '"즉시 실행"을 켜요. (끄면 실행할 때마다 물어봐요)',
  '동작 추가 → "URL 인코딩"을 넣고 입력을 "단축어 입력"(메시지 내용)으로 해요.',
  '동작 추가 → "URL 열기"를 넣고 주소를 아래처럼 만들어요: dosirak://ledger/paste?text= 뒤에 "URL 인코딩된 텍스트"를 붙여요.',
  '완료! 승인 문자가 오면 dosirak의 결제 문자 화면이 열리고 내용이 채워져요. "읽기"만 누르면 돼요.',
];

const ANDROID_STEPS = [
  '문자 앱에서 결제 문자를 길게 눌러요.',
  '"공유"를 누르고 dosirak을 골라요.',
  '결제 문자 붙여넣기 화면이 열리고 내용이 채워져요. "읽기"만 누르면 돼요.',
];

function Steps({ steps }: { steps: string[] }) {
  return (
    <View className="gap-3">
      {steps.map((s, i) => (
        <View key={s} className="flex-row gap-3">
          <View className="h-6 w-6 items-center justify-center rounded-full bg-blue-50">
            <Text className="text-xs font-bold text-blue-600">{i + 1}</Text>
          </View>
          <Text className="flex-1 text-sm leading-5 text-gray-700">{s}</Text>
        </View>
      ))}
    </View>
  );
}

/** iOS 단축어 자동화 안내(+ Android 공유하기 안내). */
export default function ShortcutsGuideScreen() {
  const test = async () => {
    const sample = '[Web발신]\nOO카드 승인\n4,500원 일시불\n11/30 08:40 카페';
    const url = `${PASTE_URL}${encodeURIComponent(sample)}`;
    try {
      await Linking.openURL(url);
    } catch {
      Alert.alert('열지 못했어요', url);
    }
  };

  return (
    <Screen edges={['bottom']}>
      <Banner
        tone="blue"
        title="결제 문자를 자동으로 가계부에"
        description="dosirak은 금융사 앱·사이트에 접속하지 않아요. 내 폰에 온 문자만 내가 직접 넘겨요."
      />
      <Card>
        <CardTitle title="iPhone · 단축어 자동화" />
        <Steps steps={IOS_STEPS} />
        <View className="mt-4 rounded-2xl bg-gray-50 p-3">
          <Text className="text-xs text-gray-500">열 주소</Text>
          <Text selectable className="mt-1 text-sm font-medium text-gray-900">
            {PASTE_URL}[URL 인코딩된 텍스트]
          </Text>
        </View>
        <Button
          label="예시 문자로 열어 보기"
          variant="secondary"
          className="mt-4"
          onPress={() => void test()}
        />
      </Card>
      <Card>
        <CardTitle title="Android · 공유하기" />
        <Steps steps={ANDROID_STEPS} />
      </Card>
    </Screen>
  );
}
