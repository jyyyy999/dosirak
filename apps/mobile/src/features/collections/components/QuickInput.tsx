/**
 * 빠른 입력: 한 줄 텍스트 → 에이전트 실행 → 확인 대기 후보 미리보기 → 확정.
 * 실행 중에 무엇을 할지는 에이전트 설정(steps)이 정한다. 앱은 text를 넘기고 결과만 읽는다.
 *
 * 음성 입력: 에이전트 설정에 voice_input 블록이 있으면 마이크 버튼이 보인다.
 * 녹음(expo-audio, m4a 모노 16kHz·32kbps, 최대 3시간) → 파일 읽기 → 업로드(진행률) → 서버가
 * 받아쓰기·요약·저장(steps). 긴 녹음은 단계와 경과 시간을 보여준다.
 */
import IconMicrophone from '@tabler/icons-react-native/IconMicrophone';
import { useQueryClient } from '@tanstack/react-query';
import type { RecordingOptions } from 'expo-audio';
import { useEffect, useRef, useState } from 'react';
import { Pressable, Text, TextInput, View } from 'react-native';

import { ApiError, ensureDeviceToken, markDeviceLost } from '@/api/client';
import { API_URL } from '@/api/config';
import { Banner, Card } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { keys as agentKeys, useAgent } from '@/features/queries';
import type { AgentConfig, RunOut } from '@/features/types';
import { palette } from '@/theme';

import { readQuickRun, runFailureMessage } from '../pending';
import { collectionKeys, useQuickRun } from '../queries';
import type { Collection, RecordCandidate } from '../types';
import { PendingPreview } from './PendingPreview';

type Notice = { tone: 'blue' | 'red' | 'gray'; title: string; description?: string };

// --- 음성 입력: 순수 로직 ------------------------------------------------------

/** 서버 voice_input 블록의 최대 길이와 같다. */
export const MAX_RECORDING_SECONDS = 3 * 60 * 60;

/** 말소리 받아쓰기에 충분한 저용량 설정. 3시간 ≈ 43MB. */
export const VOICE_RECORDING: RecordingOptions = {
  extension: '.m4a',
  sampleRate: 16000,
  numberOfChannels: 1,
  bitRate: 32000,
  android: { outputFormat: 'mpeg4', audioEncoder: 'aac' },
  ios: {
    outputFormat: 'aac ', // IOSOutputFormat.MPEG4AAC
    audioQuality: 64, // AudioQuality.MEDIUM
    linearPCMBitDepth: 16,
    linearPCMIsBigEndian: false,
    linearPCMIsFloat: false,
  },
  web: { mimeType: 'audio/webm', bitsPerSecond: 32000 },
};

/** 에이전트가 녹음을 받는지(steps에 voice_input 블록이 있는지). */
export function acceptsVoice(config: AgentConfig | null | undefined): boolean {
  return (config?.steps ?? []).some((step) => step.block === 'voice_input');
}

/** 경과 시간 표시: 59:59까지는 m:ss, 그 뒤로는 h:mm:ss. */
export function formatElapsed(millis: number): string {
  const total = Math.max(0, Math.floor(millis / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, '0');
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

/**
 * 실행 입력(data). 서버 voice_input이 받는 JSON 형태다.
 * TODO(w1): 업로드 API가 kind "audio"를 받으면 runAgentUpload(multipart)로 바꾸고 base64를 없앤다.
 */
export function voiceRunInput(base64: string, recordedAt: Date): Record<string, unknown> {
  return {
    audio: {
      filename: `recording-${recordedAt.getTime()}.m4a`,
      content_type: 'audio/mp4',
      data_base64: base64,
      recorded_at: recordedAt.toISOString(),
    },
  };
}

export type VoicePhase =
  | { kind: 'idle' }
  | { kind: 'recording'; startedAt: Date }
  | { kind: 'reading' }
  | { kind: 'uploading'; progress: number }
  | { kind: 'processing'; since: number };

/** 진행 중 단계의 안내 문구. */
export function phaseLabel(phase: VoicePhase, now: number = Date.now()): string {
  switch (phase.kind) {
    case 'reading':
      return '녹음 파일을 준비하고 있어요';
    case 'uploading':
      return `올리는 중 ${Math.round(phase.progress * 100)}%`;
    case 'processing':
      return `받아쓰고 정리하는 중 · ${formatElapsed(now - phase.since)}`;
    default:
      return '';
  }
}

// --- 음성 입력: 파일 읽기·업로드(테스트에서 바꿔 끼운다) --------------------------------

async function readBase64(uri: string): Promise<string> {
  const blob = await (await fetch(uri)).blob();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('녹음 파일을 읽지 못했어요.'));
    reader.onload = () => {
      const url = String(reader.result ?? '');
      resolve(url.slice(url.indexOf(',') + 1));
    };
    reader.readAsDataURL(blob);
  });
}

function postWithProgress(
  path: string,
  body: string,
  token: string,
  onUploadProgress: (ratio: number) => void,
  onUploaded: () => void,
): Promise<{ status: number; body: unknown }> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_URL}${path}`);
    xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    xhr.setRequestHeader('Content-Type', 'application/json');
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) onUploadProgress(event.loaded / event.total);
    };
    xhr.upload.onload = () => onUploaded();
    xhr.onerror = () => reject(new TypeError('Network request failed'));
    xhr.onload = () => {
      let parsed: unknown = null;
      try {
        parsed = JSON.parse(xhr.responseText);
      } catch {
        parsed = null;
      }
      resolve({ status: xhr.status, body: parsed });
    };
    xhr.send(body);
  });
}

/** 녹음으로 에이전트를 실행한다. 업로드 진행률을 알려주고, 401이면 복구 화면으로 보낸다. */
async function uploadVoiceRun(
  agentId: number,
  input: Record<string, unknown>,
  onUploadProgress: (ratio: number) => void,
  onUploaded: () => void,
): Promise<RunOut> {
  const path = `/agents/${agentId}/run`;
  const body = JSON.stringify({ input });
  let result = await postWithProgress(
    path,
    body,
    await ensureDeviceToken(),
    onUploadProgress,
    onUploaded,
  );
  if (result.status === 401) {
    throw markDeviceLost('rejected');
  }
  if (result.status < 200 || result.status >= 300) {
    const detail =
      result.body && typeof result.body === 'object' && 'detail' in result.body
        ? (result.body as { detail: unknown }).detail
        : result.body;
    throw new ApiError(result.status, detail);
  }
  return result.body as RunOut;
}

/** 녹음 파일 읽기·업로드. 테스트는 이 객체의 함수를 바꿔 끼운다(실제 파일·네트워크 없음). */
export const voiceIO = { readBase64, uploadVoiceRun };

// --- 음성 입력: 화면 ---------------------------------------------------------------

/**
 * expo-audio는 녹음 화면을 그릴 때만 불러온다. 네이티브 모듈이 없는 환경(웹·다른 화면의 Jest 테스트)에서
 * 빠른 입력 전체가 import 단계에서 깨지지 않게 한다.
 */
function loadAudio(): typeof import('expo-audio') {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- 녹음할 때만 네이티브 모듈을 불러온다.
  return require('expo-audio') as typeof import('expo-audio');
}

function VoiceRecorder({
  agentId,
  collectionId,
  disabled,
  onBusyChange,
  onResult,
  onError,
}: {
  agentId: number;
  collectionId: number;
  disabled: boolean;
  onBusyChange: (busy: boolean) => void;
  onResult: (run: RunOut) => void;
  onError: (notice: Notice) => void;
}) {
  const qc = useQueryClient();
  const audio = loadAudio();
  // 최대 길이(3시간)에 닿거나 시스템이 녹음을 멈추면 지금까지 녹음한 것을 바로 보낸다.
  const autoFinish = useRef<() => void>(() => undefined);
  const recorder = audio.useAudioRecorder(VOICE_RECORDING, (status) => {
    if (status.isFinished) autoFinish.current();
  });
  const state = audio.useAudioRecorderState(recorder, 500);
  const [phase, setPhase] = useState<VoicePhase>({ kind: 'idle' });
  const [, setTick] = useState(0);
  const finishing = useRef(false);

  useEffect(() => {
    onBusyChange(phase.kind !== 'idle');
  }, [phase.kind, onBusyChange]);

  // 서버 처리를 기다리는 동안 경과 시간을 1초마다 다시 그린다.
  useEffect(() => {
    if (phase.kind !== 'processing') return;
    const timer = setInterval(() => setTick((t) => t + 1), 1000);
    return () => clearInterval(timer);
  }, [phase.kind]);

  const start = async () => {
    try {
      const permission = await audio.requestRecordingPermissionsAsync();
      if (!permission.granted) {
        onError({
          tone: 'red',
          title: '마이크 권한이 필요해요',
          description: '설정에서 마이크 권한을 허용해 주세요',
        });
        return;
      }
      await audio.setAudioModeAsync({
        allowsRecording: true,
        playsInSilentMode: true,
        allowsBackgroundRecording: true,
      });
      await recorder.prepareToRecordAsync();
      recorder.record({ forDuration: MAX_RECORDING_SECONDS });
      finishing.current = false;
      setPhase({ kind: 'recording', startedAt: new Date() });
    } catch {
      onError({ tone: 'red', title: '녹음을 시작하지 못했어요' });
    }
  };

  const cancel = async () => {
    finishing.current = true;
    try {
      await recorder.stop();
    } catch {
      // 이미 멈춘 녹음
    }
    await audio.setAudioModeAsync({ allowsRecording: false }).catch(() => undefined);
    setPhase({ kind: 'idle' });
  };

  const finish = async (startedAt: Date) => {
    if (finishing.current) return;
    finishing.current = true;
    try {
      await recorder.stop().catch(() => undefined); // 이미 멈췄으면(최대 길이) 그대로 둔다
      await audio.setAudioModeAsync({ allowsRecording: false }).catch(() => undefined);
      const uri = recorder.uri;
      if (!uri) throw new Error('녹음 파일이 없어요.');
      setPhase({ kind: 'reading' });
      const base64 = await voiceIO.readBase64(uri);
      setPhase({ kind: 'uploading', progress: 0 });
      const run = await voiceIO.uploadVoiceRun(
        agentId,
        voiceRunInput(base64, startedAt),
        (progress) => setPhase({ kind: 'uploading', progress }),
        () => setPhase({ kind: 'processing', since: Date.now() }),
      );
      void qc.invalidateQueries({ queryKey: collectionKeys.detail(collectionId) });
      void qc.invalidateQueries({ queryKey: agentKeys.runs(agentId) });
      onResult(run);
    } catch (e) {
      onError({ tone: 'red', title: '녹음을 보내지 못했어요', description: errorMessage(e) });
    } finally {
      setPhase({ kind: 'idle' });
    }
  };

  useEffect(() => {
    autoFinish.current = () => {
      if (phase.kind === 'recording') void finish(phase.startedAt);
    };
  });

  if (phase.kind === 'recording') {
    return (
      <Card className="py-3">
        <View className="flex-row items-center gap-3">
          <View className="h-2.5 w-2.5 rounded-full bg-red-500" />
          <Text testID="voice-elapsed" className="flex-1 text-base font-semibold text-gray-900">
            녹음 중 {formatElapsed(state.durationMillis)}
          </Text>
          <Pressable
            testID="voice-cancel"
            accessibilityRole="button"
            accessibilityLabel="녹음 취소"
            onPress={() => void cancel()}
            className="rounded-xl bg-gray-100 px-3 py-2.5 active:opacity-80"
          >
            <Text className="text-sm font-semibold text-gray-600">취소</Text>
          </Pressable>
          <Pressable
            testID="voice-stop"
            accessibilityRole="button"
            accessibilityLabel="녹음 끝내고 보내기"
            onPress={() => void finish(phase.startedAt)}
            className="rounded-xl bg-blue-500 px-4 py-2.5 active:opacity-80"
          >
            <Text className="text-sm font-semibold text-white">끝내고 보내기</Text>
          </Pressable>
        </View>
        <Text className="mt-2 text-xs text-gray-500">
          최대 3시간까지 녹음해요. 화면을 꺼도 녹음은 계속돼요.
        </Text>
      </Card>
    );
  }

  if (phase.kind !== 'idle') {
    return (
      <Card className="py-3">
        <Text testID="voice-progress" className="text-sm font-semibold text-gray-900">
          {phaseLabel(phase)}
        </Text>
        {phase.kind === 'uploading' ? (
          <View className="mt-2 h-1.5 overflow-hidden rounded-full bg-gray-100">
            <View
              className="h-full rounded-full bg-blue-500"
              style={{ width: `${Math.round(phase.progress * 100)}%` }}
            />
          </View>
        ) : null}
        {phase.kind === 'processing' ? (
          <Text className="mt-1 text-xs text-gray-500">
            긴 녹음은 몇 분 걸려요. 이 화면을 닫지 말아 주세요.
          </Text>
        ) : null}
      </Card>
    );
  }

  return (
    <Pressable
      testID="voice-start"
      accessibilityRole="button"
      accessibilityLabel="음성으로 입력하기"
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={() => void start()}
      className={`flex-row items-center justify-center gap-2 rounded-2xl border px-4 py-3 ${
        disabled ? 'border-gray-100 bg-gray-50' : 'border-blue-100 bg-blue-50 active:opacity-80'
      }`}
    >
      <IconMicrophone
        size={18}
        color={disabled ? palette.tertiary : palette.accent}
        strokeWidth={2}
      />
      <Text className={`text-sm font-semibold ${disabled ? 'text-gray-400' : 'text-blue-600'}`}>
        녹음해서 입력하기
      </Text>
    </Pressable>
  );
}

// --- 빠른 입력 ---------------------------------------------------------------------

export function QuickInput({
  agentId,
  collection,
  placeholder,
  autoFocus,
  initialText,
}: {
  agentId: number;
  collection: Collection;
  placeholder?: string;
  autoFocus?: boolean;
  /** 예시 문장을 눌러 들어오면 입력창에 미리 채운다. */
  initialText?: string;
}) {
  const [text, setText] = useState(initialText ?? '');
  const [notice, setNotice] = useState<Notice | null>(null);
  const [pending, setPending] = useState<{
    runId: number;
    items: RecordCandidate[];
    sourceText?: string;
  } | null>(null);
  const [voiceBusy, setVoiceBusy] = useState(false);
  const run = useQuickRun(agentId, collection.id);
  const agent = useAgent(agentId);
  const voice = acceptsVoice(agent.data?.config);

  const showResult = (result: RunOut, source: 'text' | 'voice', sourceText?: string) => {
    const failure = runFailureMessage(result);
    if (failure) {
      setNotice({ tone: 'red', title: '기록하지 못했어요', description: failure });
      return;
    }
    if (source === 'text') setText('');
    const { saved, pending: candidates } = readQuickRun(result, collection.spec.key);
    if (candidates.length) setPending({ runId: result.id, items: candidates, sourceText });
    if (saved) {
      setNotice({ tone: 'blue', title: `${saved}건 저장했어요` });
    } else if (!candidates.length) {
      setNotice({
        tone: 'gray',
        title: '저장할 내용을 찾지 못했어요',
        description: '조금 더 자세히 적거나 직접 추가해 주세요',
      });
    }
  };

  const submit = () => {
    const value = text.trim();
    if (!value || run.isPending || voiceBusy) return;
    setNotice(null);
    run.mutate(value, {
      onSuccess: (result) => showResult(result, 'text', value),
      onError: (e) =>
        setNotice({ tone: 'red', title: '보내지 못했어요', description: errorMessage(e) }),
    });
  };

  const canSend = text.trim().length > 0 && !run.isPending && !voiceBusy;
  return (
    <View className="gap-3">
      <Card className="py-3">
        <View className="flex-row items-center gap-2">
          <TextInput
            testID="quick-input"
            accessibilityLabel="한 줄로 기록하기"
            className="flex-1 py-2 text-base text-gray-900"
            placeholderTextColor="#B0B8C1"
            placeholder={placeholder ?? `${collection.name}, 한 줄로 적어 보세요`}
            value={text}
            onChangeText={setText}
            onSubmitEditing={submit}
            returnKeyType="send"
            editable={!run.isPending && !voiceBusy}
            autoFocus={autoFocus}
          />
          <Pressable
            testID="quick-send"
            accessibilityRole="button"
            accessibilityLabel="보내기"
            accessibilityState={{ disabled: !canSend }}
            disabled={!canSend}
            onPress={submit}
            className={`rounded-xl px-4 py-2.5 ${canSend ? 'bg-blue-500 active:opacity-80' : 'bg-gray-100'}`}
          >
            <Text className={`text-sm font-semibold ${canSend ? 'text-white' : 'text-gray-400'}`}>
              {run.isPending ? '읽는 중' : '기록'}
            </Text>
          </Pressable>
        </View>
      </Card>
      {voice ? (
        <VoiceRecorder
          agentId={agentId}
          collectionId={collection.id}
          disabled={run.isPending}
          onBusyChange={setVoiceBusy}
          onResult={(result) => showResult(result, 'voice')}
          onError={setNotice}
        />
      ) : null}
      {notice ? (
        <Banner
          testID="quick-notice"
          tone={notice.tone}
          title={notice.title}
          description={notice.description}
        />
      ) : null}
      {pending ? (
        <PendingPreview
          key={pending.runId}
          collectionId={collection.id}
          collectionName={collection.name}
          spec={collection.spec}
          candidates={pending.items}
          sourceText={pending.sourceText}
          onDone={(saved) => {
            setPending(null);
            if (saved) setNotice({ tone: 'blue', title: `${saved}건 저장했어요` });
          }}
        />
      ) : null}
    </View>
  );
}
