/**
 * 학교 화면에서 과제 가져오기(X1·X2).
 * 사용자가 웹뷰에서 직접 로그인 → 일정 읽기를 누르면 이 폰에서 일정 목록을 읽음 →
 * 이번 달 과제는 하나씩 눌러 상세 내용(설명·배점·제출방식·첨부 이름)을 읽음(최대 15개) →
 * 미리보기에서 고름 → 고른 것만 서버에 저장. 비밀번호·쿠키는 읽지도 보내지도 않는다.
 */
import IconCheck from '@tabler/icons-react-native/IconCheck';
import IconChevronDown from '@tabler/icons-react-native/IconChevronDown';
import IconChevronLeft from '@tabler/icons-react-native/IconChevronLeft';
import IconChevronUp from '@tabler/icons-react-native/IconChevronUp';
import IconLock from '@tabler/icons-react-native/IconLock';
import IconLockOpen from '@tabler/icons-react-native/IconLockOpen';
import { Stack, useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Alert, Pressable, StyleSheet, Text, View } from 'react-native';
import type { WebViewMessageEvent } from 'react-native-webview';

import {
  GlassBar,
  GroupedScroll,
  ListRow,
  ProgressLine,
  Section,
  SheetHeader,
  Press,
} from '@/components/ios';
import { errorMessage } from '@/features/api';
import { useImportAssignments } from '@/features/queries';
import {
  buildDetailScript,
  buildInjectedScript,
  buildOpenItemScript,
  defaultSelection,
  DetailReader,
  detailTargets,
  FALLBACK_MESSAGE,
  formatDue,
  getSchoolAdapter,
  keyFields,
  markSchoolConnected,
  markSchoolImported,
  outcomeOf,
  parsePageMessage,
  savedMessage,
  timeoutOutcome,
  toImportRequest,
  useRefreshSchoolStatus,
  withDetails,
  type FailReason,
  type ImportItem,
  type ReadOutcome,
} from '@/features/school-import';
import { WebView, type WebViewRef } from '@/features/school-import/webview';
import { hairline, palette, radius, space, tabBar, useInsets } from '@/theme';

const READ_TIMEOUT_MS = 30_000;
/** 떠 있는 진행 바 높이 + 웹뷰와의 틈. 웹뷰 아래쪽이 바에 가리지 않게 둔다. */
const BAR_SPACE = 84;

type Phase =
  | { kind: 'browsing'; hint?: string | null }
  | { kind: 'reading' }
  | { kind: 'details'; current: number; total: number }
  | {
      kind: 'preview';
      items: ImportItem[];
      skipped: number;
      selected: Set<number>;
      expanded: Set<number>;
    }
  | { kind: 'failed'; reason: FailReason; debug?: string };

/** 주소 칸: 실제 주소의 호스트만(경로·검색어는 줄인다) */
export function displayHost(url: string): string {
  return url.replace(/^https?:\/\//, '').replace(/[/?#].*$/, '');
}

/** 미리보기 한 줄: 본문(누르면 상세 펼침) · 오른쪽 파란 ✓(선택). */
function ItemRow({
  item,
  checked,
  expanded,
  last,
  onToggle,
  onExpand,
}: {
  item: ImportItem;
  checked: boolean;
  expanded: boolean;
  last: boolean;
  onToggle: () => void;
  onExpand: () => void;
}) {
  const course = item.courseName
    ? `${item.courseName}${item.section ? `(${item.section})` : ''}`
    : null;
  const detail = item.detail;
  const Chevron = expanded ? IconChevronUp : IconChevronDown;
  return (
    <View style={{ minHeight: space.rowMin }}>
      <View className="flex-row items-center" style={{ paddingLeft: space.rowInset }}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={
            detail ? `${item.title} 내용 ${expanded ? '접기' : '보기'}` : undefined
          }
          accessibilityState={detail ? { expanded } : undefined}
          onPress={detail ? onExpand : onToggle}
          className="flex-1 flex-row items-center gap-2 py-3"
        >
          <View className="flex-1">
            <Text className="text-body text-label" numberOfLines={2}>
              {item.title}
            </Text>
            <Text className="mt-0.5 text-sub text-secondary" numberOfLines={1}>
              {[course, formatDue(item)].filter(Boolean).join(' · ')}
              {item.status === '제출' ? ' · 제출' : ''}
            </Text>
          </View>
          {item.status === '미제출' ? <Text className="text-sub text-danger">미제출</Text> : null}
          {detail ? <Chevron size={16} color={palette.tertiary} strokeWidth={2.2} /> : null}
        </Pressable>
        <Pressable
          accessibilityRole="checkbox"
          accessibilityState={{ checked }}
          accessibilityLabel={`${item.title} 넣기`}
          onPress={onToggle}
          style={styles.check}
        >
          {checked ? <IconCheck size={20} color={palette.accent} strokeWidth={2.6} /> : null}
        </Pressable>
      </View>
      {detail && expanded ? (
        <View
          testID="import-detail"
          className="gap-1 pb-3"
          style={{ paddingLeft: space.rowInset, paddingRight: space.touch }}
        >
          {keyFields(detail).map((f) => (
            <Text key={f.label} className="text-sub text-secondary">
              {f.label} · {f.value}
            </Text>
          ))}
          {detail.description ? (
            <Text className="text-sub text-secondary" numberOfLines={3}>
              {detail.description}
            </Text>
          ) : null}
          {detail.attachments.length > 0 ? (
            <Text className="text-sub text-secondary" numberOfLines={2}>
              첨부 · {detail.attachments.join(', ')}
            </Text>
          ) : null}
        </View>
      ) : null}
      {last ? null : <View style={[styles.separator, { left: space.rowInset }]} />}
    </View>
  );
}

/** 웹뷰 위 상단 바: ‹ 취소 · 학교 이름. */
function TopBar({ title, onCancel }: { title: string; onCancel: () => void }) {
  const insets = useInsets();
  return (
    <View className="flex-row items-center px-2 pb-2" style={{ paddingTop: insets.top + 6 }}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="취소"
        onPress={onCancel}
        hitSlop={8}
        className="flex-row items-center"
        style={{ minHeight: space.touch, minWidth: 72 }}
      >
        <IconChevronLeft size={24} color={palette.accent} strokeWidth={2.2} />
        <Text className="text-body text-accent">취소</Text>
      </Pressable>
      <Text
        accessibilityRole="header"
        className="flex-1 text-center text-body font-semibold text-label"
        numberOfLines={1}
      >
        {title}
      </Text>
      <View style={{ minWidth: 72 }} />
    </View>
  );
}

/** 떠 있는 바 안 작은 동작 버튼(글자만). primary는 파랑 굵게. */
function BarButton({
  label,
  onPress,
  disabled,
  primary,
  testID,
}: {
  label: string;
  onPress: () => void;
  disabled?: boolean;
  primary?: boolean;
  testID?: string;
}) {
  return (
    <Press
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      hitSlop={6}
      style={{
        minHeight: space.touch,
        justifyContent: 'center',
        paddingHorizontal: 6,
        opacity: disabled ? 0.4 : 1,
      }}
      pressedStyle={{ opacity: 0.6 }}
    >
      <Text className={`text-body text-accent ${primary ? 'font-semibold' : ''}`}>{label}</Text>
    </Press>
  );
}

export default function SchoolImportScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const adapter = getSchoolAdapter(id);
  const script = useMemo(() => (adapter ? buildInjectedScript(adapter) : null), [adapter]);
  const save = useImportAssignments();
  const refreshStatus = useRefreshSchoolStatus();
  const insets = useInsets();

  const webview = useRef<WebViewRef>(null);
  const [url, setUrl] = useState(adapter?.startUrl ?? '');
  const [phase, setPhaseState] = useState<Phase>({ kind: 'browsing' });
  const phaseRef = useRef<Phase>(phase);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** "일정 읽기"로 첫 화면을 다시 부른 뒤 도착하면 수동으로 읽는다 */
  const manualPending = useRef(false);
  /** 과제 상세를 하나씩 읽는 중이면 있다 */
  const reader = useRef<DetailReader | null>(null);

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
      reader.current?.dispose();
    },
    [],
  );

  const showPreview = useCallback(
    (items: ImportItem[], skipped: number) => {
      reader.current = null;
      setPhase({
        kind: 'preview',
        items,
        skipped,
        selected: defaultSelection(items),
        expanded: new Set(),
      });
    },
    [setPhase],
  );

  /** 목록을 읽은 뒤: 이번 달 과제의 상세 화면을 하나씩 열어 읽는다. 읽을 게 없으면 바로 미리보기. */
  const readDetails = useCallback(
    (items: ImportItem[], skipped: number) => {
      const targets = adapter ? detailTargets(items) : [];
      if (!adapter || targets.length === 0) {
        showPreview(items, skipped);
        return;
      }
      const web = () => webview.current;
      reader.current?.dispose();
      reader.current = new DetailReader(targets, {
        isReadyPage: (u) => adapter.isReadyPage(u),
        isDetailPage: (u) => adapter.isDetailPage(u),
        listUrl: adapter.backToList(),
        goTo: (u) => web()?.injectJavaScript(`window.location.href = ${JSON.stringify(u)}; true;`),
        inject: (code) => web()?.injectJavaScript(code),
        openScript: (index) =>
          buildOpenItemScript(adapter, {
            index,
            item: items[index]!,
          }),
        detailScript: (index) => buildDetailScript(adapter, { index }),
        onProgress: (current, total) => setPhase({ kind: 'details', current, total }),
        onDone: (details) => showPreview(withDetails(items, details), skipped),
      });
      reader.current.start();
    },
    [adapter, setPhase, showPreview],
  );

  const apply = useCallback(
    (outcome: ReadOutcome) => {
      if (outcome.kind === 'preview') {
        if (adapter) void markSchoolConnected(adapter.id);
        readDetails(outcome.items, outcome.skipped);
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
    [adapter, setPhase, readDetails],
  );

  const read = useCallback(() => {
    if (!script) {
      setPhase({ kind: 'failed', reason: 'no-script' });
      return;
    }
    setPhase({ kind: 'reading' });
    webview.current?.injectJavaScript(script);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const current = phaseRef.current;
      if (current.kind === 'reading') apply(timeoutOutcome(false));
    }, READ_TIMEOUT_MS);
  }, [script, setPhase, apply]);

  /** "일정 읽기": 일정 화면이면 바로 읽고, 아니면 첫 화면을 다시 불러 도착하면 읽는다. */
  const readNow = () => {
    if (!adapter) return;
    if (adapter.isReadyPage(url)) {
      read();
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
      <GroupedScroll>
        <Section>
          <ListRow title="지원하지 않는 학교예요" tone="muted" />
        </Section>
      </GroupedScroll>
    );
  }

  const onLoadEnd = (loaded: string) => {
    setUrl(loaded);
    if (phaseRef.current.kind === 'details') {
      reader.current?.loadEnd(loaded);
      return;
    }
    // 메인 밖에서 일정 읽기를 눌렀을 때만 도착 후 읽는다.
    if (phaseRef.current.kind !== 'browsing' || !adapter.isReadyPage(loaded)) return;
    const manual = manualPending.current;
    manualPending.current = false;
    if (manual) read();
  };

  const onMessage = (event: WebViewMessageEvent) => {
    const from = event.nativeEvent.url;
    const message = parsePageMessage(event.nativeEvent.data);
    if (!message) return;
    if (message.type === 'detail') {
      // 상세를 읽는 중에, 학교 일정·상세 화면에서 온 것만 받는다.
      if (phaseRef.current.kind !== 'details') return;
      if (!adapter.isDetailPage(from) && (message.detail || !adapter.isReadyPage(from))) return;
      reader.current?.message(message.index, message.detail);
      return;
    }
    // 읽는 중에, 일정 화면에서 온 메시지만 받는다.
    if (phaseRef.current.kind !== 'reading' || !adapter.isReadyPage(from)) return;
    const current = phaseRef.current;
    if (current.kind === 'reading') apply(outcomeOf(message, false));
  };

  const toggle = (index: number) => {
    if (phase.kind !== 'preview') return;
    const selected = new Set(phase.selected);
    if (selected.has(index)) selected.delete(index);
    else selected.add(index);
    setPhase({ ...phase, selected });
  };

  const expand = (index: number) => {
    if (phase.kind !== 'preview') return;
    const expanded = new Set(phase.expanded);
    if (expanded.has(index)) expanded.delete(index);
    else expanded.add(index);
    setPhase({ ...phase, expanded });
  };

  const submit = () => {
    if (phase.kind !== 'preview') return;
    const chosen = phase.items.filter((_, index) => phase.selected.has(index));
    save.mutate(toImportRequest(chosen, adapter.id === 'syu-eclass' ? adapter.id : undefined), {
      onSuccess: (result) => {
        void markSchoolImported(adapter.id).then(refreshStatus);
        Alert.alert(
          '과제를 가져왔어요',
          savedMessage(result.created.length, result.skipped, result.updated),
        );
        router.navigate('/assignments');
      },
      onError: (e) => Alert.alert('넣지 못했어요', errorMessage(e)),
    });
  };

  const showWeb = phase.kind === 'browsing' || phase.kind === 'reading' || phase.kind === 'details';
  const title = `${adapter.schoolName} ${adapter.systemName}`;
  const secure = url.startsWith('https://');
  const Lock = secure ? IconLock : IconLockOpen;
  const progressText =
    phase.kind === 'details'
      ? `과제 내용 읽는 중 ${phase.current}/${phase.total}`
      : phase.kind === 'reading'
        ? '일정 읽는 중'
        : phase.kind === 'browsing'
          ? (phase.hint ?? '로그인한 뒤 일정 읽기를 눌러 주세요.')
          : '';
  const progress =
    phase.kind === 'details'
      ? phase.total > 0
        ? (phase.current - 1) / phase.total
        : 0
      : phase.kind === 'reading'
        ? 0.15
        : null;

  return (
    <View className="flex-1 bg-grouped">
      <Stack.Screen options={{ title, headerShown: !showWeb && phase.kind !== 'preview' }} />
      {showWeb ? (
        <>
          <TopBar title={title} onCancel={() => router.back()} />
          <View style={styles.address}>
            <Lock size={14} color={palette.secondary} strokeWidth={2} />
            <Text testID="school-url" className="text-sub text-secondary" numberOfLines={1}>
              {displayHost(url)}
            </Text>
          </View>
          <Text
            className="mb-2 mt-1.5 text-center text-footnote text-secondary"
            style={{ paddingHorizontal: space.headerInset }}
          >
            dosirak은 비밀번호를 보지 않아요.
          </Text>
        </>
      ) : null}

      <View
        pointerEvents={phase.kind === 'details' ? 'none' : 'auto'}
        style={
          showWeb
            ? [styles.web, { marginBottom: tabBar.bottom + insets.bottom + BAR_SPACE }]
            : styles.hidden
        }
      >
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
        <View style={[styles.floating, { bottom: tabBar.bottom + insets.bottom }]}>
          <GlassBar radius={radius.group} contentStyle={styles.glassContent}>
            <View className="flex-row items-center gap-2">
              <Text
                testID={phase.kind === 'details' ? 'detail-progress' : 'read-progress'}
                className="flex-1 text-sub text-label"
                numberOfLines={2}
              >
                {progressText}
              </Text>
              {phase.kind === 'details' ? (
                <BarButton
                  testID="skip-details"
                  label="건너뛰기"
                  onPress={() => reader.current?.skip()}
                />
              ) : (
                <BarButton
                  testID="read-now"
                  label="일정 읽기"
                  primary
                  disabled={phase.kind === 'reading'}
                  onPress={readNow}
                />
              )}
            </View>
            {progress !== null ? <ProgressLine ratio={progress} /> : null}
          </GlassBar>
        </View>
      ) : null}

      {phase.kind === 'failed' ? (
        <GroupedScroll>
          <Section
            testID="import-failed"
            footer="학교 화면이 바뀌었거나 일정이 없을 수 있어요. 일정 목록을 캡처해 두거나 과제를 직접 추가할 수 있어요."
          >
            <ListRow title={FALLBACK_MESSAGE} titleLines={3} />
          </Section>
          {/* TODO(x1): 스크린샷으로 과제를 넣는 경로가 생기면 여기서 연결한다. */}
          <Section
            footer={
              <Text testID="import-fail-reason" className="text-footnote text-secondary">
                이유: {phase.reason}
                {phase.debug ? `\n${phase.debug}` : ''}
              </Text>
            }
          >
            <ListRow
              testID="back-to-school"
              title="학교 화면으로 돌아가기"
              tone="accent"
              onPress={backToSchool}
            />
            <ListRow
              title="과제 직접 추가"
              tone="accent"
              onPress={() => router.push('/timetable/assignment')}
            />
          </Section>
        </GroupedScroll>
      ) : null}

      {phase.kind === 'preview' ? (
        <View className="flex-1" style={{ paddingTop: insets.top }}>
          <SheetHeader
            title="가져올 과제"
            onCancel={backToSchool}
            onConfirm={submit}
            confirmLabel={`${phase.selected.size}개 넣기`}
            confirmDisabled={phase.selected.size === 0 || save.isPending}
          />
          <GroupedScroll>
            <Text
              className="mb-4 mt-1 text-footnote text-secondary"
              style={{ paddingHorizontal: space.headerInset }}
            >
              고른 것만 넣어요. 줄을 누르면 과제 내용을 볼 수 있어요.
            </Text>
            <PreviewSection
              title="과제"
              phase={phase}
              kind="assignment"
              onToggle={toggle}
              onExpand={expand}
              empty="가져온 과제가 없어요"
            />
            <PreviewSection
              title="학사 일정"
              phase={phase}
              kind="academic"
              onToggle={toggle}
              onExpand={expand}
              footer={
                phase.skipped > 0
                  ? `읽지 못한 일정 ${phase.skipped}개는 뺐어요. 필요하면 직접 추가해 주세요.`
                  : undefined
              }
            />
          </GroupedScroll>
        </View>
      ) : null}
    </View>
  );
}

function PreviewSection({
  title,
  phase,
  kind,
  onToggle,
  onExpand,
  empty,
  footer,
}: {
  title: string;
  phase: Extract<Phase, { kind: 'preview' }>;
  kind: ImportItem['kind'];
  onToggle: (index: number) => void;
  onExpand: (index: number) => void;
  empty?: string;
  footer?: string;
}) {
  const rows = phase.items
    .map((item, index) => ({ item, index }))
    .filter((row) => row.item.kind === kind);
  if (rows.length === 0 && !empty) {
    return footer ? (
      <Text
        className="mb-6 text-footnote text-secondary"
        style={{ paddingHorizontal: space.headerInset }}
      >
        {footer}
      </Text>
    ) : null;
  }
  return (
    <Section header={`${title} ${rows.length}`} footer={footer}>
      {rows.length === 0 ? (
        <ListRow title={empty ?? ''} tone="muted" />
      ) : (
        rows.map(({ item, index }, i) => (
          <ItemRow
            key={`${index}-${item.title}`}
            item={item}
            checked={phase.selected.has(index)}
            expanded={phase.expanded.has(index)}
            last={i === rows.length - 1}
            onToggle={() => onToggle(index)}
            onExpand={() => onExpand(index)}
          />
        ))
      )}
    </Section>
  );
}

const styles = StyleSheet.create({
  address: {
    marginHorizontal: space.groupInset,
    height: 36,
    borderRadius: radius.field,
    backgroundColor: palette.field,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    paddingHorizontal: 12,
  },
  web: {
    flex: 1,
    marginHorizontal: 8,
    borderRadius: radius.group,
    overflow: 'hidden',
    backgroundColor: palette.surface,
  },
  hidden: { height: 0, overflow: 'hidden' },
  floating: { position: 'absolute', left: tabBar.side, right: tabBar.side },
  glassContent: { paddingHorizontal: 18, paddingVertical: 10, gap: 8 },
  check: {
    width: space.touch + 8,
    minHeight: space.rowMin,
    alignItems: 'center',
    justifyContent: 'center',
  },
  separator: {
    position: 'absolute',
    right: 0,
    bottom: 0,
    height: hairline,
    backgroundColor: palette.separator,
  },
});
