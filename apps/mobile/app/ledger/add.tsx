import * as DocumentPicker from 'expo-document-picker';
import * as ImagePicker from 'expo-image-picker';
import { useRouter } from 'expo-router';
import { Alert, ActivityIndicator, Pressable, Text, View } from 'react-native';

import { Button, Card, ErrorView, IconCircle, Screen } from '@/components/ui';
import { errorMessage, type LocalFile, type UploadKind } from '@/features/api';
import { useLedgerOutcome, useLedgerRun, validateUpload } from '@/features/ledgerRun';
import { useAgent, useAgentByTemplate, useCreateAgent } from '@/features/queries';
import { acceptedInputs } from '@/lib/configView';

function Option({
  emoji,
  title,
  description,
  onPress,
  disabled,
  testID,
}: {
  emoji: string;
  title: string;
  description: string;
  onPress: () => void;
  disabled?: boolean;
  testID?: string;
}) {
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      disabled={disabled}
      onPress={onPress}
      className={`flex-row items-center rounded-3xl bg-white p-5 ${disabled ? 'opacity-40' : 'active:opacity-70'}`}
    >
      <IconCircle emoji={emoji} tone="blue" />
      <View className="ml-3 flex-1">
        <Text className="text-base font-semibold text-gray-900">{title}</Text>
        <Text className="mt-0.5 text-sm text-gray-500">{description}</Text>
      </View>
      <Text className="text-xl text-gray-300">›</Text>
    </Pressable>
  );
}

export default function AddTransactionSheet() {
  const router = useRouter();
  const agents = useAgentByTemplate('ledger');
  const { agent, isPending } = agents;
  const detail = useAgent(agent?.id ?? 0);
  const create = useCreateAgent();
  const run = useLedgerRun(agent?.id);
  const handleOutcome = useLedgerOutcome();

  // 설정을 아직 못 받았으면 템플릿 기본(셋 다 받음)으로 본다.
  const accepts = detail.data?.config
    ? acceptedInputs(detail.data.config)
    : ['sms_text', 'statement_file', 'receipt_image'];

  const upload = (kind: UploadKind, file: LocalFile & { size?: number | null }) => {
    const problem = validateUpload(kind, file);
    if (problem) {
      Alert.alert('올릴 수 없는 파일이에요', problem);
      return;
    }
    run.mutate(
      { type: 'file', kind, file },
      {
        onSuccess: handleOutcome,
        onError: (e) => Alert.alert('보내지 못했어요', errorMessage(e)),
      },
    );
  };

  const pickReceipt = async (source: 'camera' | 'library') => {
    const permission =
      source === 'camera'
        ? await ImagePicker.requestCameraPermissionsAsync()
        : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!permission.granted) {
      Alert.alert('권한이 필요해요', '설정에서 사진 접근을 허용해 주세요.');
      return;
    }
    const options: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'], quality: 0.7 };
    const result =
      source === 'camera'
        ? await ImagePicker.launchCameraAsync(options)
        : await ImagePicker.launchImageLibraryAsync(options);
    const asset = result.canceled ? undefined : result.assets[0];
    if (!asset) {
      return;
    }
    upload('receipt_image', {
      uri: asset.uri,
      name: asset.fileName ?? 'receipt.jpg',
      mimeType: asset.mimeType ?? 'image/jpeg',
      size: asset.fileSize,
    });
  };

  const pickStatement = async () => {
    const result = await DocumentPicker.getDocumentAsync({
      type: [
        'text/csv',
        'text/comma-separated-values',

        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      ],
      copyToCacheDirectory: true,
    });
    const asset = result.canceled ? undefined : result.assets[0];
    if (!asset) {
      return;
    }
    upload('statement_file', {
      uri: asset.uri,
      name: asset.name,
      mimeType: asset.mimeType ?? 'text/csv',
      size: asset.size,
    });
  };

  if (agents.isError || detail.isError) {
    const failed = agents.isError ? agents : detail;
    return (
      <Screen edges={['bottom']}>
        <ErrorView error={failed.error} onRetry={() => void failed.refetch()} />
      </Screen>
    );
  }

  if (!isPending && !agent) {
    return (
      <Screen edges={['bottom']}>
        <Card>
          <Text className="text-lg font-bold text-gray-900">가계부 에이전트가 필요해요</Text>
          <Text className="mt-1 text-sm text-gray-500">
            문자·영수증·명세서를 읽어 정리하려면 먼저 가계부 에이전트를 추가해 주세요. 직접 입력은
            바로 할 수 있어요.
          </Text>
          <Button
            label="가계부 에이전트 추가"
            className="mt-4"
            loading={create.isPending}
            onPress={() =>
              create.mutate('ledger', {
                onError: (e) => Alert.alert('추가하지 못했어요', errorMessage(e)),
              })
            }
          />
        </Card>
        <Option
          emoji="✏️"
          title="직접 입력"
          description="금액과 가맹점을 적어요"
          onPress={() => router.replace('/ledger/manual')}
        />
      </Screen>
    );
  }

  const busy = run.isPending;
  return (
    <Screen edges={['bottom']}>
      {busy ? (
        <View className="flex-row items-center gap-3 rounded-2xl bg-blue-50 p-4">
          <ActivityIndicator color="#3182F6" />
          <Text className="text-sm font-medium text-blue-700">가계부 에이전트가 읽고 있어요…</Text>
        </View>
      ) : null}
      <Option
        testID="add-manual"
        emoji="✏️"
        title="직접 입력"
        description="금액과 가맹점을 적어요"
        disabled={busy}
        onPress={() => router.replace('/ledger/manual')}
      />
      <Option
        testID="add-sms"
        emoji="💬"
        title="결제 문자 붙여넣기"
        description="카드 승인 문자를 여러 건 한 번에"
        disabled={busy || !accepts.includes('sms_text')}
        onPress={() => router.replace('/ledger/paste')}
      />
      <Option
        testID="add-camera"
        emoji="📷"
        title="영수증 촬영"
        description="AI가 금액과 가맹점을 읽어요"
        disabled={busy || !accepts.includes('receipt_image')}
        onPress={() => void pickReceipt('camera')}
      />
      <Option
        testID="add-library"
        emoji="🖼️"
        title="앨범에서 영수증 고르기"
        description="저장해 둔 영수증 사진"
        disabled={busy || !accepts.includes('receipt_image')}
        onPress={() => void pickReceipt('library')}
      />
      <Option
        testID="add-file"
        emoji="📄"
        title="카드 명세서 (CSV·엑셀)"
        description="카드사에서 받은 이용 내역 파일"
        disabled={busy || !accepts.includes('statement_file')}
        onPress={() => void pickStatement()}
      />
      <Text className="px-1 text-xs text-gray-400">
        읽은 내용은 바로 저장하지 않고, 확인 화면에서 고친 뒤 저장해요. 파일은 10MB까지 올릴 수
        있어요.
      </Text>
    </Screen>
  );
}
