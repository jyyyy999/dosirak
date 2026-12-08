import IconCheck from '@tabler/icons-react-native/IconCheck';
import IconPaperclip from '@tabler/icons-react-native/IconPaperclip';
import { Stack, useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Pressable, Text, View } from 'react-native';

import {
  CheckCircle,
  GroupedScroll,
  InputRow,
  ListRow,
  Section,
  SheetHeader,
} from '@/components/ios';
import { errorMessage } from '@/features/api';
import {
  useAssignments,
  useCourses,
  useDeleteAssignment,
  useSaveAssignment,
} from '@/features/queries';
import { detailKindLabel, visibleFields } from '@/features/school-import/preview';
import { getSchoolAdapter } from '@/features/school-import/registry';
import type { Assignment } from '@/features/types';
import { remainingText } from '@/lib/assignments';
import { addDays, formatDateTime, formatTime, seoulDateKey, seoulParts } from '@/lib/format';
import { validateAssignment, type AssignmentForm } from '@/lib/forms';
import { palette, space } from '@/theme';

const NUMBER = { fontVariant: ['tabular-nums' as const] };

/** 설명 앞부분 줄 수. 넘으면 "더 보기". */
const DESCRIPTION_LINES = 4;

/** 과제 상세 맨 아래 꼬리말: 어디서·언제 가져온 과제인지. 예: "삼육대학교 e-Class에서 12월 7일에 가져왔어요." */
export function sourceFooter(
  source: string | null | undefined,
  importedAt?: string | null,
): string | null {
  if (!source) return null;
  const adapter = getSchoolAdapter(source);
  const where = adapter ? `${adapter.schoolName} ${adapter.systemName}` : '학교';
  if (!importedAt) return `${where}에서 가져왔어요.`;
  const day = seoulParts(importedAt);
  return `${where}에서 ${day.month}월 ${day.day}일에 가져왔어요.`;
}

function Value({ text, danger }: { text: string; danger?: boolean }) {
  return (
    <Text
      className={`flex-shrink text-right text-body ${danger ? 'text-danger' : 'text-secondary'}`}
      style={NUMBER}
      selectable
    >
      {text}
    </Text>
  );
}

/**
 * 과제 상세(저장된 과제): 큰 제목 + "과목 · 종류" → 마감·남은 시간·가져온 항목 → 설명 → 첨부
 * → 제출했어요 / e-Class에서 열기 → 꼬리말. 가져온 내용이 없으면 그 그룹은 숨긴다.
 * 고치기·삭제는 맨 아래 따로 둔다.
 */
function AssignmentDetail({
  assignment,
  courseName,
  onEdit,
}: {
  assignment: Assignment;
  courseName?: string;
  onEdit: () => void;
}) {
  const router = useRouter();
  const save = useSaveAssignment();
  const remove = useDeleteAssignment();
  const [more, setMore] = useState(false);
  const fields = visibleFields(assignment.details_json?.fields).filter((f) => f.label !== '마감일');
  const attachments = assignment.details_json?.attachments ?? [];
  const kind = detailKindLabel(assignment.kind);
  const adapter = assignment.source ? getSchoolAdapter(assignment.source) : undefined;
  const openSchool = adapter
    ? () => router.push({ pathname: '/school-import/[id]', params: { id: adapter.id } })
    : undefined;
  const description = assignment.description ?? '';
  const long = description.split('\n').length > DESCRIPTION_LINES || description.length > 160;
  const hasSchool = fields.length > 0 || !!assignment.submitted_at || !!kind;

  const toggleDone = () =>
    save.mutate(
      { id: assignment.id, body: { done: !assignment.done } },
      { onError: (e) => Alert.alert('바꾸지 못했어요', errorMessage(e)) },
    );
  const confirmDelete = () =>
    Alert.alert('과제를 삭제할까요?', '', [
      { text: '취소', style: 'cancel' },
      {
        text: '삭제',
        style: 'destructive',
        onPress: () =>
          remove.mutate(assignment.id, {
            onSuccess: () => router.back(),
            onError: (e) => Alert.alert('삭제하지 못했어요', errorMessage(e)),
          }),
      },
    ]);

  return (
    <GroupedScroll>
      <View className="px-5 pb-5 pt-3">
        <Text accessibilityRole="header" className="text-[28px] font-bold leading-9 text-label">
          {assignment.title}
        </Text>
        {courseName || kind ? (
          <Text className="mt-1 text-sub text-secondary">
            {[courseName, kind].filter(Boolean).join(' · ')}
          </Text>
        ) : null}
      </View>

      <Section testID={hasSchool ? 'assignment-school-details' : 'assignment-due'}>
        <ListRow title="마감" right={<Value text={formatDateTime(assignment.due_at)} />} />
        {assignment.done ? null : (
          <ListRow
            title="남은 시간"
            right={<Value text={remainingText(assignment.due_at)} danger />}
          />
        )}
        {fields.map((f, i) => (
          <ListRow key={`${f.label}-${i}`} title={f.label} right={<Value text={f.value} />} />
        ))}
        {assignment.submitted_at ? (
          <ListRow
            title="제출한 시각"
            right={<Value text={formatDateTime(assignment.submitted_at)} />}
          />
        ) : null}
      </Section>

      {description ? (
        <Section header="설명">
          <View style={{ paddingHorizontal: space.rowInset, paddingVertical: 12 }}>
            <Text
              testID="assignment-description"
              className="text-body text-label"
              numberOfLines={more ? undefined : DESCRIPTION_LINES}
              selectable
            >
              {description}
            </Text>
            {long ? (
              <Pressable
                accessibilityRole="button"
                onPress={() => setMore((v) => !v)}
                hitSlop={8}
                className="mt-1 self-start"
              >
                <Text className="text-body text-accent">{more ? '접기' : '더 보기'}</Text>
              </Pressable>
            ) : null}
          </View>
        </Section>
      ) : null}

      {attachments.length > 0 ? (
        <Section header="첨부" footer="파일은 학교 화면에서 받을 수 있어요.">
          {attachments.map((name) => (
            <ListRow
              key={name}
              title={name}
              left={<IconPaperclip size={20} color={palette.secondary} strokeWidth={1.8} />}
              onPress={openSchool}
            />
          ))}
        </Section>
      ) : null}

      <Section footer={sourceFooter(assignment.source, assignment.imported_at) ?? undefined}>
        <ListRow
          testID="assignment-done"
          title="제출했어요"
          left={<CheckCircle checked={assignment.done} label="제출했어요" onPress={toggleDone} />}
          onPress={toggleDone}
          chevron={false}
        />
        {adapter ? (
          <ListRow title={`${adapter.systemName}에서 열기`} tone="accent" onPress={openSchool} />
        ) : null}
      </Section>

      <Section>
        <ListRow testID="assignment-edit" title="수정" tone="accent" onPress={onEdit} />
        <ListRow title="삭제" tone="danger" onPress={confirmDelete} />
      </Section>
    </GroupedScroll>
  );
}

/** 과제 추가·수정 시트. 저장은 위 오른쪽 ✓. */
function AssignmentEditor({ existing, onCancel }: { existing?: Assignment; onCancel: () => void }) {
  const router = useRouter();
  const courses = useCourses();
  const save = useSaveAssignment();
  const today = seoulDateKey(new Date());
  const id = existing?.id;

  const [form, setForm] = useState<AssignmentForm>(() => ({
    title: existing?.title ?? '',
    courseId: existing?.course_id ?? null,
    dueDate: existing ? seoulDateKey(existing.due_at) : addDays(today, 7),
    dueTime: existing ? formatTime(existing.due_at) : '23:59',
  }));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = <K extends keyof AssignmentForm>(key: K, value: AssignmentForm[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  // 과목 이름이 같은 수업(주 2회 등)은 하나로 보여준다.
  const courseOptions = (courses.data ?? []).filter(
    (c, i, list) => list.findIndex((x) => x.name === c.name) === i,
  );

  const submit = () => {
    const result = validateAssignment(form);
    if (!result.ok) {
      setErrors(result.errors);
      return;
    }
    setErrors({});
    const { done: _done, ...changes } = result.value;
    save.mutate(
      { id, body: id ? changes : result.value },
      {
        onSuccess: () => (id ? onCancel() : router.back()),
        onError: (e) => Alert.alert('저장하지 못했어요', errorMessage(e)),
      },
    );
  };

  return (
    <View className="flex-1 bg-grouped">
      <SheetHeader
        title={id ? '과제 수정' : '새 과제'}
        onCancel={onCancel}
        onConfirm={submit}
        confirmLabel={id ? '수정' : '추가'}
        confirmDisabled={save.isPending}
      />
      <GroupedScroll>
        <Section>
          <InputRow
            accessibilityLabel="과제"
            placeholder="예: 연결 리스트 구현"
            value={form.title}
            onChangeText={(v) => set('title', v)}
            error={errors.title}
          />
        </Section>
        {courseOptions.length > 0 ? (
          <Section header="과목">
            {courseOptions.map((c) => (
              <ListRow
                key={c.id}
                title={c.name}
                accessibilityLabel={`과목 ${c.name}`}
                right={
                  form.courseId === c.id ? (
                    <IconCheck size={20} color={palette.accent} strokeWidth={2.4} />
                  ) : null
                }
                chevron={false}
                onPress={() => set('courseId', form.courseId === c.id ? null : c.id)}
              />
            ))}
          </Section>
        ) : null}
        <Section
          header="마감"
          footer="마감 알림 시점은 수업·과제 알림 반찬 설정에서 바꿀 수 있어요."
        >
          {[
            { label: '오늘', n: 0 },
            { label: '내일', n: 1 },
            { label: '일주일 뒤', n: 7 },
          ].map(({ label, n }) => (
            <ListRow
              key={label}
              title={label}
              right={
                form.dueDate === addDays(today, n) ? (
                  <IconCheck size={20} color={palette.accent} strokeWidth={2.4} />
                ) : null
              }
              chevron={false}
              onPress={() => set('dueDate', addDays(today, n))}
            />
          ))}
          <InputRow
            label="날짜"
            accessibilityLabel="마감 날짜"
            placeholder="YYYY-MM-DD"
            value={form.dueDate}
            onChangeText={(v) => set('dueDate', v)}
            error={errors.dueDate}
          />
          <InputRow
            label="시간"
            accessibilityLabel="시간"
            placeholder="23:59"
            value={form.dueTime}
            onChangeText={(v) => set('dueTime', v)}
            error={errors.dueTime}
          />
        </Section>
      </GroupedScroll>
    </View>
  );
}

export default function AssignmentScreen() {
  const router = useRouter();
  const { id: rawId } = useLocalSearchParams<{ id?: string }>();
  const id = rawId ? Number(rawId) : undefined;
  const courses = useCourses();
  const assignments = useAssignments();
  const existing = id ? assignments.data?.find((a) => a.id === id) : undefined;
  const [editing, setEditing] = useState(false);

  if (!id || editing) {
    return (
      <>
        <Stack.Screen options={{ headerShown: false }} />
        <AssignmentEditor
          key={existing?.id ?? 'new'}
          existing={existing}
          onCancel={() => (existing ? setEditing(false) : router.back())}
        />
      </>
    );
  }
  if (!existing) {
    return (
      <GroupedScroll>
        <Section>
          <ListRow title={assignments.isPending ? '불러오는 중' : '과제를 찾지 못했어요'} />
        </Section>
      </GroupedScroll>
    );
  }
  return (
    <>
      <Stack.Screen options={{ title: '', headerShown: true }} />
      <AssignmentDetail
        assignment={existing}
        courseName={courses.data?.find((c) => c.id === existing.course_id)?.name}
        onEdit={() => setEditing(true)}
      />
    </>
  );
}
