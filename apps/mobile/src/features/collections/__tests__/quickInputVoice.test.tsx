/**
 * 빠른 입력의 음성 입력: 녹음 → 파일 읽기 → 업로드(진행률) → 서버 처리 → 결과 알림.
 * expo-audio·파일 읽기·업로드는 목업이다(실제 마이크·네트워크 없음).
 */
import { act, fireEvent, screen, waitFor } from '@testing-library/react-native';

import type { AgentConfig, RunOut } from '@/features/types';
import { mockApi, renderScreen } from '@/testing/render';

import {
  acceptsVoice,
  formatElapsed,
  MAX_RECORDING_SECONDS,
  phaseLabel,
  QuickInput,
  VOICE_RECORDING,
  voiceIO,
  voiceRunInput,
} from '../components/QuickInput';
import { run, WORKOUT, WORKOUT_AGENT, WORKOUT_AGENT_CONFIG } from '../fixtures';

const mockRecorder = {
  prepareToRecordAsync: jest.fn(() => Promise.resolve()),
  record: jest.fn(),
  stop: jest.fn(() => Promise.resolve()),
  uri: 'file:///cache/recording.m4a' as string | null,
};
const mockPermission = { granted: true };
const mockSetAudioMode = jest.fn((_mode: unknown) => Promise.resolve());

jest.mock('expo-audio', () => ({
  useAudioRecorder: () => mockRecorder,
  useAudioRecorderState: () => ({ isRecording: true, durationMillis: 3_725_000 }),
  requestRecordingPermissionsAsync: () => Promise.resolve(mockPermission),
  setAudioModeAsync: (mode: unknown) => mockSetAudioMode(mode),
}));

const LECTURE_CONFIG: AgentConfig = {
  ...WORKOUT_AGENT_CONFIG,
  name: '강의 요약',
  steps: [
    { block: 'voice_input', config: {} },
    { block: 'chunk_text', config: {} },
    { block: 'llm_summarize', config: {} },
    { block: 'summary_record', config: { collection: 'workout' } },
    { block: 'save_records', config: {} },
  ],
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const originalIO = { ...voiceIO };

beforeEach(() => {
  jest.clearAllMocks();
  mockPermission.granted = true;
  mockRecorder.uri = 'file:///cache/recording.m4a';
  voiceIO.readBase64 = jest.fn(() => Promise.resolve('QUJD'));
});

afterAll(() => {
  Object.assign(voiceIO, originalIO);
});

async function renderQuick(config: AgentConfig = LECTURE_CONFIG) {
  mockApi({ [`GET /agents/${WORKOUT_AGENT.id}`]: { ...WORKOUT_AGENT, config } });
  return renderScreen(<QuickInput agentId={WORKOUT_AGENT.id} collection={WORKOUT} />);
}

// --- 순수 로직 --------------------------------------------------------------------

describe('음성 입력 도우미', () => {
  it('voice_input 블록이 있는 에이전트만 녹음을 받는다', () => {
    expect(acceptsVoice(LECTURE_CONFIG)).toBe(true);
    expect(acceptsVoice(WORKOUT_AGENT_CONFIG)).toBe(false);
    expect(acceptsVoice(null)).toBe(false);
  });

  it('경과 시간을 m:ss, 한 시간이 넘으면 h:mm:ss로 보여준다', () => {
    expect(formatElapsed(0)).toBe('0:00');
    expect(formatElapsed(65_400)).toBe('1:05');
    expect(formatElapsed(3_725_000)).toBe('1:02:05');
    expect(formatElapsed(MAX_RECORDING_SECONDS * 1000)).toBe('3:00:00');
  });

  it('서버 voice_input이 받는 JSON 입력을 만든다', () => {
    const at = new Date('2026-12-02T01:01:00Z');
    expect(voiceRunInput('QUJD', at)).toEqual({
      audio: {
        filename: `recording-${at.getTime()}.m4a`,
        content_type: 'audio/mp4',
        data_base64: 'QUJD',
        recorded_at: '2026-12-02T01:01:00.000Z',
      },
    });
  });

  it('단계 문구', () => {
    expect(phaseLabel({ kind: 'reading' })).toBe('녹음 파일을 준비하고 있어요');
    expect(phaseLabel({ kind: 'uploading', progress: 0.426 })).toBe('올리는 중 43%');
    expect(phaseLabel({ kind: 'processing', since: 0 }, 125_000)).toBe(
      '받아쓰고 정리하는 중 · 2:05',
    );
  });

  it('말소리용 저용량 m4a로 녹음한다', () => {
    expect(VOICE_RECORDING).toMatchObject({
      extension: '.m4a',
      sampleRate: 16000,
      numberOfChannels: 1,
      bitRate: 32000,
    });
  });
});

// --- 화면 ---------------------------------------------------------------------------

describe('QuickInput 음성 입력', () => {
  it('녹음을 받지 않는 에이전트에는 마이크 버튼이 없다', async () => {
    await renderQuick(WORKOUT_AGENT_CONFIG);
    expect(await screen.findByTestId('quick-input')).toBeOnTheScreen();
    await waitFor(() => expect(screen.queryByTestId('voice-start')).toBeNull());
  });

  it('녹음 → 업로드 진행률 → 처리 중 → 저장 알림', async () => {
    const upload = deferred<RunOut>();
    const progress: { onProgress?: (r: number) => void; onUploaded?: () => void } = {};
    const uploadMock = jest.fn(
      (
        _agentId: number,
        _input: Record<string, unknown>,
        onProgress: (r: number) => void,
        onUploaded: () => void,
      ) => {
        progress.onProgress = onProgress;
        progress.onUploaded = onUploaded;
        return upload.promise;
      },
    );
    voiceIO.uploadVoiceRun = uploadMock;
    await renderQuick();

    await fireEvent.press(await screen.findByTestId('voice-start'));
    expect(await screen.findByTestId('voice-elapsed')).toHaveTextContent(/녹음 중 1:02:05/);
    expect(mockRecorder.record).toHaveBeenCalledWith({ forDuration: MAX_RECORDING_SECONDS });
    expect(mockSetAudioMode).toHaveBeenCalledWith(
      expect.objectContaining({ allowsRecording: true, allowsBackgroundRecording: true }),
    );
    // 녹음 중에는 텍스트로 보낼 수 없다
    expect(screen.getByTestId('quick-input')).toHaveProp('editable', false);

    await fireEvent.press(screen.getByTestId('voice-stop'));
    await waitFor(() => expect(uploadMock).toHaveBeenCalled());
    expect(mockRecorder.stop).toHaveBeenCalled();
    expect(voiceIO.readBase64).toHaveBeenCalledWith('file:///cache/recording.m4a');
    const [agentId, input] = uploadMock.mock.calls[0] ?? [];
    expect(agentId).toBe(WORKOUT_AGENT.id);
    expect(input).toMatchObject({ audio: { data_base64: 'QUJD', content_type: 'audio/mp4' } });

    await act(async () => progress.onProgress?.(0.42));
    expect(screen.getByTestId('voice-progress')).toHaveTextContent(/올리는 중 42%/);
    await act(async () => progress.onUploaded?.());
    expect(screen.getByTestId('voice-progress')).toHaveTextContent(/받아쓰고 정리하는 중/);

    await act(async () => upload.resolve(run({ saved_record_ids: [41], records: [] })));
    expect(await screen.findByTestId('quick-notice')).toHaveTextContent(/1건 저장했어요/);
    expect(await screen.findByTestId('voice-start')).toBeOnTheScreen();
  });

  it('실행이 실패하면 이유를 보여준다', async () => {
    voiceIO.uploadVoiceRun = jest.fn(() =>
      Promise.resolve({ ...run({}, 'failed'), error: 'voice_input: 녹음이 너무 길어요.' }),
    );
    await renderQuick();
    await fireEvent.press(await screen.findByTestId('voice-start'));
    await fireEvent.press(await screen.findByTestId('voice-stop'));
    expect(await screen.findByTestId('quick-notice')).toHaveTextContent(/녹음이 너무 길어요/);
  });

  it('AI를 쓸 수 없으면(skipped_llm) 안내한다', async () => {
    voiceIO.uploadVoiceRun = jest.fn(() => Promise.resolve(run({}, 'skipped_llm')));
    await renderQuick();
    await fireEvent.press(await screen.findByTestId('voice-start'));
    await fireEvent.press(await screen.findByTestId('voice-stop'));
    expect(await screen.findByTestId('quick-notice')).toHaveTextContent(/AI를 지금 쓸 수 없어서/);
  });

  it('업로드 오류·파일 없음은 보내지 못했다고 알린다', async () => {
    voiceIO.uploadVoiceRun = jest.fn(() => Promise.reject(new TypeError('Network request failed')));
    await renderQuick();
    await fireEvent.press(await screen.findByTestId('voice-start'));
    await fireEvent.press(await screen.findByTestId('voice-stop'));
    expect(await screen.findByTestId('quick-notice')).toHaveTextContent(/녹음을 보내지 못했어요/);

    mockRecorder.uri = null;
    await fireEvent.press(await screen.findByTestId('voice-start'));
    await fireEvent.press(await screen.findByTestId('voice-stop'));
    await waitFor(() => expect(voiceIO.uploadVoiceRun).toHaveBeenCalledTimes(1));
  });

  it('마이크 권한이 없으면 녹음하지 않는다', async () => {
    mockPermission.granted = false;
    await renderQuick();
    await fireEvent.press(await screen.findByTestId('voice-start'));
    expect(await screen.findByTestId('quick-notice')).toHaveTextContent(/마이크 권한이 필요해요/);
    expect(mockRecorder.record).not.toHaveBeenCalled();
  });

  it('취소하면 보내지 않고 처음으로 돌아간다', async () => {
    voiceIO.uploadVoiceRun = jest.fn();
    await renderQuick();
    await fireEvent.press(await screen.findByTestId('voice-start'));
    await fireEvent.press(await screen.findByTestId('voice-cancel'));
    expect(await screen.findByTestId('voice-start')).toBeOnTheScreen();
    expect(voiceIO.uploadVoiceRun).not.toHaveBeenCalled();
  });
});
