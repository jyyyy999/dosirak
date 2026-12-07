import { useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Text, View } from 'react-native';

import { BottomBar, Button, Card, CardTitle, Chip, Field, Screen } from '@/components/ui';
import { errorMessage } from '@/features/api';
import {
  useAssignments,
  useCourses,
  useDeleteAssignment,
  useSaveAssignment,
} from '@/features/queries';
import { detailKindLabel, visibleFields } from '@/features/school-import/preview';
import type { Assignment } from '@/features/types';
import { addDays, formatDateTime, formatTime, seoulDateKey } from '@/lib/format';
import { validateAssignment, type AssignmentForm } from '@/lib/forms';

export default function AssignmentEditScreen() {
  const router = useRouter();
  const { id: rawId } = useLocalSearchParams<{ id?: string }>();
  const id = rawId ? Number(rawId) : undefined;
  const courses = useCourses();
  const assignments = useAssignments();
  const existing = id ? assignments.data?.find((a) => a.id === id) : undefined;
  const save = useSaveAssignment();
  const remove = useDeleteAssignment();
  const today = seoulDateKey(new Date());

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
        onSuccess: () => router.back(),
        onError: (e) => Alert.alert('저장하지 못했어요', errorMessage(e)),
      },
    );
  };

  const confirmDelete = () => {
    if (!id) {
      return;
    }
    Alert.alert('과제를 삭제할까요?', '', [
      { text: '취소', style: 'cancel' },
      {
        text: '삭제',
        style: 'destructive',
        onPress: () =>
          remove.mutate(id, {
            onSuccess: () => router.back(),
            onError: (e) => Alert.alert('삭제하지 못했어요', errorMessage(e)),
          }),
      },
    ]);
  };

  return (
    <Screen
      edges={['bottom']}
      footer={
        <BottomBar>
          {id ? (
            <Button label="삭제" variant="danger" className="flex-1" onPress={confirmDelete} />
          ) : null}
          <Button
            testID="assignment-save"
            label={id ? '수정' : '추가'}
            className="flex-[2]"
            loading={save.isPending}
            onPress={submit}
          />
        </BottomBar>
      }
    >
      <Card className="gap-4">
        <Field
          label="과제"
          placeholder="예: 연결 리스트 구현"
          value={form.title}
          onChangeText={(v) => set('title', v)}
          error={errors.title}
        />
        {courseOptions.length > 0 ? (
          <View className="gap-1.5">
            <Text className="text-sm font-medium text-gray-500">과목 (선택)</Text>
            <View className="flex-row flex-wrap gap-2">
              {courseOptions.map((c) => (
                <Chip
                  key={c.id}
                  label={c.name}
                  selected={form.courseId === c.id}
                  onPress={() => set('courseId', form.courseId === c.id ? null : c.id)}
                />
              ))}
            </View>
          </View>
        ) : null}
      </Card>
      <Card className="gap-4">
        <View className="flex-row flex-wrap gap-2">
          {[
            { label: '오늘', n: 0 },
            { label: '내일', n: 1 },
            { label: '일주일 뒤', n: 7 },
          ].map(({ label, n }) => (
            <Chip
              key={label}
              label={label}
              selected={form.dueDate === addDays(today, n)}
              onPress={() => set('dueDate', addDays(today, n))}
            />
          ))}
        </View>
        <View className="flex-row gap-3">
          <View className="flex-1">
            <Field
              label="마감 날짜"
              placeholder="YYYY-MM-DD"
              value={form.dueDate}
              onChangeText={(v) => set('dueDate', v)}
              error={errors.dueDate}
            />
          </View>
          <View className="w-28">
            <Field
              label="시간"
              placeholder="23:59"
              value={form.dueTime}
              onChangeText={(v) => set('dueTime', v)}
              error={errors.dueTime}
            />
          </View>
        </View>
        <Text className="text-xs text-gray-400">
          마감 알림 시점은 수업·과제 알림 반찬 설정에서 바꿀 수 있어요.
        </Text>
      </Card>
      {existing ? <SchoolDetails assignment={existing} /> : null}
    </Screen>
  );
}

/** 학교 가져오기로 읽은 과제 내용(설명·항목·첨부 이름). 없으면 아무것도 그리지 않는다. */
function SchoolDetails({ assignment }: { assignment: Assignment }) {
  const fields = visibleFields(assignment.details_json?.fields);
  const attachments = assignment.details_json?.attachments ?? [];
  const kind = detailKindLabel(assignment.kind);
  const rows = [
    ...(kind ? [{ label: '종류', value: kind }] : []),
    ...fields,
    ...(assignment.submitted_at
      ? [{ label: '제출한 시각', value: formatDateTime(assignment.submitted_at) }]
      : []),
  ];
  if (rows.length === 0 && !assignment.description && attachments.length === 0) return null;
  return (
    <Card testID="assignment-school-details" className="gap-3">
      <CardTitle title="학교 과제 내용" />
      {rows.map((row, i) => (
        <View key={`${row.label}-${i}`} className="flex-row gap-3">
          <Text className="w-24 text-sm text-gray-500">{row.label}</Text>
          <Text className="flex-1 text-sm text-gray-900" selectable>
            {row.value}
          </Text>
        </View>
      ))}
      {assignment.description ? (
        <View className="gap-1">
          <Text className="text-sm text-gray-500">설명</Text>
          <Text testID="assignment-description" className="text-base text-gray-900" selectable>
            {assignment.description}
          </Text>
        </View>
      ) : null}
      {attachments.length > 0 ? (
        <View className="gap-1">
          <Text className="text-sm text-gray-500">첨부</Text>
          {attachments.map((name) => (
            <Text key={name} className="text-sm text-gray-900" selectable>
              {name}
            </Text>
          ))}
          <Text className="text-xs text-gray-400">파일은 학교 화면에서 받을 수 있어요.</Text>
        </View>
      ) : null}
    </Card>
  );
}
