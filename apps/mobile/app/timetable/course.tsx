import { useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { Alert, Text, View } from 'react-native';

import { BottomBar, Button, Card, Chip, Field, Screen } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { useCourses, useDeleteCourse, useSaveCourse } from '@/features/queries';
import { formatClock, WEEKDAY_KO } from '@/lib/format';
import { validateCourse, type CourseForm } from '@/lib/forms';

const NOTIFY_PRESETS = [0, 5, 10, 15, 30, 60, 120, 180];

export default function CourseEditScreen() {
  const router = useRouter();
  const { id: rawId } = useLocalSearchParams<{ id?: string }>();
  const id = rawId ? Number(rawId) : undefined;
  const courses = useCourses();
  const existing = id ? courses.data?.find((c) => c.id === id) : undefined;
  const save = useSaveCourse();
  const remove = useDeleteCourse();

  const [form, setForm] = useState<CourseForm>(() => ({
    name: existing?.name ?? '',
    weekday: existing?.weekday ?? 0,
    start: existing ? formatClock(existing.start_time) : '09:00',
    end: existing ? formatClock(existing.end_time) : '10:15',
    room: existing?.room ?? '',
    notifyBeforeMin: String(existing?.notify_before_min ?? 10),
  }));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = <K extends keyof CourseForm>(key: K, value: CourseForm[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  const submit = () => {
    const result = validateCourse(form);
    if (!result.ok) {
      setErrors(result.errors);
      return;
    }
    setErrors({});
    save.mutate(
      { id, body: result.value },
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
    Alert.alert('수업을 삭제할까요?', '이 수업의 알림도 함께 사라져요.', [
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

  const notify = Number.parseInt(form.notifyBeforeMin || '0', 10);

  return (
    <Screen
      edges={['bottom']}
      footer={
        <BottomBar>
          {id ? (
            <Button label="삭제" variant="danger" className="flex-1" onPress={confirmDelete} />
          ) : null}
          <Button
            testID="course-save"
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
          label="과목"
          placeholder="예: 자료구조"
          value={form.name}
          onChangeText={(v) => set('name', v)}
          error={errors.name}
        />
        <View className="gap-1.5">
          <Text className="text-sm font-medium text-gray-500">요일</Text>
          <View className="flex-row flex-wrap gap-2">
            {WEEKDAY_KO.map((label, d) => (
              <Chip
                key={label}
                label={label}
                selected={form.weekday === d}
                onPress={() => set('weekday', d)}
              />
            ))}
          </View>
        </View>
        <View className="flex-row gap-3">
          <View className="flex-1">
            <Field
              label="시작"
              placeholder="09:00"
              value={form.start}
              onChangeText={(v) => set('start', v)}
              error={errors.start}
            />
          </View>
          <View className="flex-1">
            <Field
              label="끝"
              placeholder="10:15"
              value={form.end}
              onChangeText={(v) => set('end', v)}
              error={errors.end}
            />
          </View>
        </View>
        <Field
          label="강의실 (선택)"
          placeholder="예: 공학관 301"
          value={form.room}
          onChangeText={(v) => set('room', v)}
        />
      </Card>

      <Card className="gap-3">
        <Text className="text-sm font-medium text-gray-500">
          수업 알림 · {notify > 0 ? `${notify}분 전` : '알림 없음'}
        </Text>
        <View className="flex-row flex-wrap gap-2">
          {NOTIFY_PRESETS.map((m) => (
            <Chip
              key={m}
              label={m === 0 ? '끄기' : `${m}분 전`}
              selected={notify === m}
              onPress={() => set('notifyBeforeMin', String(m))}
            />
          ))}
        </View>
        <Field
          label="직접 입력(분)"
          keyboardType="number-pad"
          value={form.notifyBeforeMin}
          onChangeText={(v) => set('notifyBeforeMin', v)}
          error={errors.notifyBeforeMin}
        />
      </Card>
    </Screen>
  );
}
