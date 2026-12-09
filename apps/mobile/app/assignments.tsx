import IconDownload from '@tabler/icons-react-native/IconDownload';
import IconPlus from '@tabler/icons-react-native/IconPlus';
import { useRouter } from 'expo-router';
import { Alert, Text, View } from 'react-native';

import { CheckCircle, GroupedScroll, LargeTitle, ListRow, Section } from '@/components/ios';
import { ErrorView, Loading } from '@/components/ui';
import { errorMessage } from '@/features/api';
import { useAssignments, useCourses, useSaveAssignment } from '@/features/queries';
import { SCHOOL_ADAPTERS } from '@/features/school-import/registry';
import { lastImportText, useSchoolStatus } from '@/features/school-import/status';
import type { Assignment } from '@/features/types';
import { formatDateTime, formatDday } from '@/lib/format';
import { groupDeadlines } from '@/lib/assignments';
import { palette } from '@/theme';

function AssignmentRow({
  item,
  courseName,
  now,
  onToggle,
  onPress,
}: {
  item: Assignment;
  courseName?: string;
  now: Date;
  onToggle: () => void;
  onPress: () => void;
}) {
  return (
    <ListRow
      testID={`assignment-${item.id}`}
      title={item.title}
      subtitle={[courseName, formatDateTime(item.due_at)].filter(Boolean).join(' · ')}
      tone={item.done ? 'muted' : 'default'}
      left={<CheckCircle checked={item.done} label={`${item.title} 완료`} onPress={onToggle} />}
      right={
        <Text
          className={`text-body ${item.done ? 'text-secondary' : 'text-danger'}`}
          style={{ fontVariant: ['tabular-nums'] }}
        >
          {item.done ? '제출' : formatDday(item.due_at, now)}
        </Text>
      }
      onPress={onPress}
    />
  );
}

/** 과제(기록 탭 안): 오늘 마감 / 다가오는 마감 → 학교에서 가져오기. */
export default function AssignmentsScreen() {
  const router = useRouter();
  const courses = useCourses();
  const assignments = useAssignments();
  const save = useSaveAssignment();
  const school = useSchoolStatus();
  const now = new Date();

  const toggleDone = (a: Assignment) =>
    save.mutate(
      { id: a.id, body: { done: !a.done } },
      { onError: (e) => Alert.alert('바꾸지 못했어요', errorMessage(e)) },
    );
  const courseName = (a: Assignment) => courses.data?.find((c) => c.id === a.course_id)?.name;
  const open = (a: Assignment) =>
    router.push({ pathname: '/timetable/assignment', params: { id: String(a.id) } });
  const rows = (items: Assignment[]) =>
    items.map((a) => (
      <AssignmentRow
        key={a.id}
        item={a}
        courseName={courseName(a)}
        now={now}
        onToggle={() => toggleDone(a)}
        onPress={() => open(a)}
      />
    ));

  const groups = assignments.data ? groupDeadlines(assignments.data, now) : null;
  const adapter = SCHOOL_ADAPTERS[0];
  const last = adapter ? school.data?.lastImport[adapter.id] : undefined;

  return (
    <View className="flex-1 bg-grouped">
      <GroupedScroll
        refreshing={assignments.isRefetching}
        onRefresh={() => {
          void courses.refetch();
          void assignments.refetch();
        }}
      >
        <LargeTitle title="과제" belowHeader />
        {assignments.isPending ? (
          <Section>
            <View className="py-3">
              <Loading />
            </View>
          </Section>
        ) : assignments.isError ? (
          <Section>
            <View className="px-4 py-3">
              <ErrorView error={assignments.error} onRetry={() => void assignments.refetch()} />
            </View>
          </Section>
        ) : groups ? (
          <>
            {groups.overdue.length > 0 ? (
              <Section testID="deadline-overdue" header="지난 마감">
                {rows(groups.overdue)}
              </Section>
            ) : null}
            <Section
              testID="deadline-today"
              header="오늘 마감"
              footer={groups.today.length === 0 ? '오늘 마감인 과제가 없어요' : undefined}
            >
              {rows(groups.today)}
            </Section>
            <Section
              testID="deadline-upcoming"
              header="다가오는 마감"
              footer={groups.upcoming.length === 0 ? '다가오는 마감이 없어요' : undefined}
            >
              {rows(groups.upcoming)}
            </Section>
          </>
        ) : null}

        <Section
          footer={
            adapter
              ? `${adapter.schoolName}${last ? ` · 마지막으로 가져온 때 ${lastImportText(last, now)}` : ' · 아직 가져오지 않았어요'}`
              : undefined
          }
        >
          <ListRow
            testID="school-import"
            title="학교에서 가져오기"
            tone="accent"
            left={<IconDownload size={22} color={palette.accent} strokeWidth={2} />}
            onPress={() => router.push('/school-import')}
          />
          <ListRow
            testID="add-assignment"
            title="직접 추가"
            tone="accent"
            left={<IconPlus size={22} color={palette.accent} strokeWidth={2} />}
            onPress={() => router.push('/timetable/assignment')}
          />
        </Section>
      </GroupedScroll>
    </View>
  );
}
