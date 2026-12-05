/**
 * 학교 화면에서 과제 가져오기(X1).
 * 사용자가 웹뷰에서 직접 로그인 → 메인 화면에 도착하면 이 폰에서 일정 목록을 읽음 →
 * 미리보기에서 고름 → 고른 것만 서버에 저장. 비밀번호·쿠키는 읽지도 보내지도 않는다.
 */
import { Stack, useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Alert, Pressable, ScrollView, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { WebViewMessageEvent } from 'react-native-webview';

import { Badge, BottomBar, Button, Card, CardTitle, Empty, Screen } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { useImportAssignments } from '@/features/queries';
import {
  buildInjectedScript,
  defaultSelection,
  FALLBACK_MESSAGE,
  formatDue,
  getSchoolAdapter,
  markSchoolConnected,
  outcomeOf,
  parsePageMessage,
  savedMessage,
  timeoutOutcome,
  toImportRequest,
  type FailReason,
  type ImportItem,
  type ReadOutcome,
} from '@/features/school-import';
import { WebView, type WebViewRef } from '@/features/school-import/webview';

const READ_TIMEOUT_MS = 30_000;

type Phase =
  | { kind: 'browsing'; hint?: string | null }
  | { kind: 'reading'; auto: boolean }
  | { kind: 'preview'; items: ImportItem[]; skipped: number; selected: Set<number> }
  | { kind: 'failed'; reason: FailReason; debug?: string };

/** 주소 표시줄: 실제 주소의 호스트와 경로(검색어 등은 줄인다) */
function displayUrl(url: string): string {
  return url.replace(/^https?:\/\//, '').replace(/[?#].*$/, '');
}

function ItemRow({
  item,
  checked,
  onToggle,
}: {
  item: ImportItem;
  checked: boolean;
  onToggle: () => void;
}) {
  const course = item.courseName
    ? `${item.courseName}${item.section ? `(${item.section})` : ''}`
    : null;
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityState={{ checked }}
      accessibilityLabel={`${item.title} 넣기`}
      onPress={onToggle}
      className="flex-row items-center py-3"
    >
      <View
        className={`mr-3 h-6 w-6 items-center justify-center rounded-md ${checked ? 'bg-blue-500' : 'border-2 border-gray-300'}`}
      >
        {checked ? <Text className="text-xs font-bold text-white">✓</Text> : null}
      </View>
      <View className="flex-1">
        <Text className="text-base font-medium text-gray-900" numberOfLines={2}>
          {item.title}
        </Text>
        <Text className="mt-0.5 text-sm text-gray-500">
          {[course, formatDue(item)].filter(Boolean).join(' · ')}
        </Text>
      </View>
      {item.status === '미제출' ? <Badge label="미제출" tone="red" /> : null}
      {item.status === '제출' ? <Badge label="제출" tone="green" /> : null}
    </Pressable>
  );
}

export default function SchoolImportScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const adapter = getSchoolAdapter(id);
  const script = useMemo(() => (adapter ? buildInjectedScript(adapter) : null), [adapter]);
  const save = useImportAssignments();

  const webview = useRef<WebViewRef>(null);
  const [url, setUrl] = useState(adapter?.startUrl ?? '');
  const [phase, setPhaseState] = useState<Phase>({ kind: 'browsing' });
  const phaseRef = useRef<Phase>(phase);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** "일정 읽기"로 첫 화면을 다시 부른 뒤 도착하면 수동으로 읽는다 */
  const manualPending = useRef(false);

  const setPhase = useCallback((next: Phase) => {
    phaseRef.current = next;
    setPhaseState(next);
    if (next.kind !== 'reading' && timer.current) {
      clearTimeout(timer.current);
      timer.current = null;
    }
  }, []);

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );

  const apply = useCallback(
    (outcome: ReadOutcome) => {
      if (outcome.kind === 'preview') {
        setPhase({
          kind: 'preview',
          items: outcome.items,
          skipped: outcome.skipped,
          selected: defaultSelection(outcome.items),
        });
        if (adapter) void markSchoolConnected(adapter.id);
      } else if (outcome.kind === 'browsing') {
        setPhase({ kind: 'browsing', hint: outcome.hint });
      } else {
        setPhase(
          outcome.debug
            ? { kind: 'failed', reason: outcome.reason, debug: outcome.debug }
            : { kind: 'failed', reason: outcome.reason },
        );
      }
    },
    [adapter, setPhase],
  );

  /** auto: 페이지 도착 때 알아서 읽는 것(실패해도 조용히 웹뷰에 남는다) */
  const read = useCallback(
    (auto: boolean) => {
      if (!script) {
        if (!auto) setPhase({ kind: 'failed', reason: 'no-script' });
        return;
      }
      setPhase({ kind: 'reading', auto });
      webview.current?.injectJavaScript(script);
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(() => {
        const current = phaseRef.current;
        if (current.kind === 'reading') apply(timeoutOutcome(current.auto));
      }, READ_TIMEOUT_MS);
    },
    [script, setPhase, apply],
  );

  /** "일정 읽기": 일정 화면이면 바로 읽고, 아니면 첫 화면을 다시 불러 도착하면 읽는다. */
  const readNow = () => {
    if (!adapter) return;
    if (adapter.isReadyPage(url)) {
      read(false);
      return;
    }
    manualPending.current = true;
    setPhase({ kind: 'browsing' });
    webview.current?.injectJavaScript(
      `window.location.href = ${JSON.stringify(adapter.startUrl)}; true;`,
    );
  };

  /** 학교 화면(웹뷰)으로 돌아간다. 다시 로그인하거나 화면을 직접 볼 수 있다. */
  const backToSchool = () => setPhase({ kind: 'browsing' });

  if (!adapter) {
    return (
      <Screen edges={[]}>
        <Empty title="지원하지 않는 학교예요" />
      </Screen>
    );
  }

  const onLoadEnd = (loaded: string) => {
    setUrl(loaded);
    // 로그인 후 메인에 도착하면 자동으로 읽는다. 읽는 중·미리보기 중에는 다시 읽지 않는다.
    if (phaseRef.current.kind !== 'browsing' || !adapter.isReadyPage(loaded)) return;
    const manual = manualPending.current;
    manualPending.current = false;
    read(!manual);
  };

  const onMessage = (event: WebViewMessageEvent) => {
    // 읽는 중에, 일정 화면에서 온 메시지만 받는다.
    if (phaseRef.current.kind !== 'reading' || !adapter.isReadyPage(event.nativeEvent.url)) return;
    const message = parsePageMessage(event.nativeEvent.data);
    if (!message) return;
    const current = phaseRef.current;
    if (current.kind === 'reading') apply(outcomeOf(message, current.auto));
  };

  const toggle = (index: number) => {
    if (phase.kind !== 'preview') return;
    const selected = new Set(phase.selected);
    if (selected.has(index)) selected.delete(index);
    else selected.add(index);
    setPhase({ ...phase, selected });
  };

  const submit = () => {
    if (phase.kind !== 'preview') return;
    const chosen = phase.items.filter((_, index) => phase.selected.has(index));
    save.mutate(toImportRequest(chosen), {
      onSuccess: (result) => {
        Alert.alert('과제를 가져왔어요', savedMessage(result.created.length, result.skipped));
        router.navigate('/timetable');
      },
      onError: (e) => Alert.alert('넣지 못했어요', errorMessage(e)),
    });
  };

  const showWeb = phase.kind === 'browsing' || phase.kind === 'reading';
  const title = `${adapter.schoolName} ${adapter.systemName}`;

  return (
    <SafeAreaView className="flex-1 bg-gray-100" edges={['bottom']}>
      <Stack.Screen options={{ title }} />
      {showWeb ? (
        <View className="gap-1 border-b border-gray-200 bg-white px-4 py-2">
          <Text testID="school-url" className="text-xs text-gray-500" numberOfLines={1}>
            {url.startsWith('https://') ? '🔒 ' : '⚠️ '}
            {displayUrl(url)}
          </Text>
          <Text className="text-xs font-semibold text-blue-600">
            dosirak은 비밀번호를 보지 않아요. 학교 화면에서 직접 로그인하세요.
          </Text>
        </View>
      ) : null}

      <View style={showWeb ? { flex: 1 } : { height: 0, overflow: 'hidden' }}>
        <WebView
          ref={webview}
          testID="school-webview"
          source={{ uri: adapter.startUrl }}
          userAgent={adapter.userAgent}
          onNavigationStateChange={(nav) => setUrl(nav.url)}
          onLoadEnd={(event) => onLoadEnd(event.nativeEvent.url)}
          onMessage={onMessage}
          setSupportMultipleWindows={false}
        />
      </View>

      {showWeb ? (
        <BottomBar>
          <Text className="flex-1 self-center text-sm text-gray-600">
            {phase.kind === 'reading'
              ? '일정 목록을 읽는 중…'
              : (phase.hint ?? '로그인하면 일정 목록을 자동으로 읽어요')}
          </Text>
          <Button
            testID="read-now"
            label="일정 읽기"
            small
            loading={phase.kind === 'reading'}
            disabled={phase.kind === 'reading'}
            onPress={readNow}
          />
        </BottomBar>
      ) : null}

      {phase.kind === 'failed' ? (
        <Screen edges={[]}>
          <Card testID="import-failed">
            <Text className="text-base font-semibold text-gray-900">{FALLBACK_MESSAGE}</Text>
            <Text className="mt-2 text-sm text-gray-500">
              학교 화면이 바뀌었거나 일정이 없을 수 있어요. 일정 목록을 캡처해 두거나 과제를 직접
              추가할 수 있어요.
            </Text>
          </Card>
          {/* TODO(x1): 스크린샷으로 과제를 넣는 경로가 생기면 여기서 연결한다. */}
          <Text testID="import-fail-reason" className="px-1 text-xs text-gray-400">
            이유: {phase.reason}
            {phase.debug ? `\n${phase.debug}` : ''}
          </Text>
          <Button testID="back-to-school" label="학교 화면으로 돌아가기" onPress={backToSchool} />
          <Button
            label="과제 직접 추가"
            variant="secondary"
            onPress={() => router.push('/timetable/assignment')}
          />
        </Screen>
      ) : null}

      {phase.kind === 'preview' ? (
        <>
          <ScrollView contentContainerClassName="gap-3 px-4 pb-6 pt-3">
            <PreviewSection
              title="과제"
              phase={phase}
              kind="assignment"
              onToggle={toggle}
              empty="가져온 과제가 없어요"
            />
            <PreviewSection title="학사 일정" phase={phase} kind="academic" onToggle={toggle} />
            {phase.skipped > 0 ? (
              <Text className="px-1 text-sm text-gray-500">
                읽지 못한 일정 {phase.skipped}개는 뺐어요. 필요하면 직접 추가해 주세요.
              </Text>
            ) : null}
          </ScrollView>
          <BottomBar>
            <Button label="다시 읽기" variant="secondary" onPress={backToSchool} />
            <Button
              testID="import-submit"
              className="flex-1"
              label={`${phase.selected.size}개 넣기`}
              disabled={phase.selected.size === 0}
              loading={save.isPending}
              onPress={submit}
            />
          </BottomBar>
        </>
      ) : null}
    </SafeAreaView>
  );
}

function PreviewSection({
  title,
  phase,
  kind,
  onToggle,
  empty,
}: {
  title: string;
  phase: Extract<Phase, { kind: 'preview' }>;
  kind: ImportItem['kind'];
  onToggle: (index: number) => void;
  empty?: string;
}) {
  const rows = phase.items
    .map((item, index) => ({ item, index }))
    .filter((row) => row.item.kind === kind);
  if (rows.length === 0 && !empty) return null;
  return (
    <Card>
      <CardTitle title={`${title} ${rows.length}개`} />
      {rows.length === 0 ? (
        <Empty title={empty ?? ''} />
      ) : (
        rows.map(({ item, index }) => (
          <ItemRow
            key={`${index}-${item.title}`}
            item={item}
            checked={phase.selected.has(index)}
            onToggle={() => onToggle(index)}
          />
        ))
      )}
    </Card>
  );
}
