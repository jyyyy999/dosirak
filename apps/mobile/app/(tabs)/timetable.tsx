import { useRouter } from 'expo-router';
import { Alert, Pressable, Text, View } from 'react-native';

import {
  Badge,
  Button,
  Card,
  CardTitle,
  Empty,
  ErrorView,
  Header,
  Loading,
  Screen,
} from '@/components/ui';
import { errorMessage } from '@/features/api';
import { useAssignments, useCourses, useSaveAssignment } from '@/features/queries';
import type { Assignment, Course } from '@/features/types';
import {
  daysUntil,
  formatClock,
  formatDateTime,
  formatDday,
  seoulParts,
  WEEKDAY_KO,
} from '@/lib/format';
import { blockPosition, courseColor, gridRange, sortAssignments } from '@/lib/timetable';

const HOUR_HEIGHT = 48;
const TIME_COL = 28;

function WeekGrid({ courses, onPress }: { courses: Course[]; onPress: (c: Course) => void }) {
  const { startHour, endHour, days } = gridRange(courses);
  const hours = Array.from({ length: endHour - startHour }, (_, i) => startHour + i);
  const today = seoulParts(new Date()).weekday;

  return (
    <View testID="week-grid">
      <View className="flex-row" style={{ paddingLeft: TIME_COL }}>
        {days.map((d) => (
          <View key={d} className="flex-1 items-center pb-2">
            <Text
              className={`text-xs font-semibold ${d === today ? 'text-blue-500' : 'text-gray-500'}`}
            >
              {WEEKDAY_KO[d]}
            </Text>
          </View>
        ))}
      </View>
      <View className="flex-row">
        <View style={{ width: TIME_COL }}>
          {hours.map((h) => (
            <Text key={h} className="text-[10px] text-gray-400" style={{ height: HOUR_HEIGHT }}>
              {h}
            </Text>
          ))}
        </View>
        {days.map((d) => (
          <View
            key={d}
            className="flex-1 border-l border-gray-100"
            style={{ height: hours.length * HOUR_HEIGHT }}
          >
            {hours.map((h) => (
              <View key={h} className="border-t border-gray-100" style={{ height: HOUR_HEIGHT }} />
            ))}
            {courses
              .filter((c) => c.weekday === d)
              .map((c) => {
                const pos = blockPosition(c, startHour, HOUR_HEIGHT);
                const color = courseColor(c.name);
                return (
                  <Pressable
                    key={c.id}
                    testID={`course-${c.id}`}
                    accessibilityLabel={`${WEEKDAY_KO[d]}요일 ${c.name} ${formatClock(c.start_time)}`}
                    onPress={() => onPress(c)}
                    className="absolute left-0.5 right-0.5 overflow-hidden rounded-lg p-1"
                    style={{ top: pos.top, height: pos.height, backgroundColor: color.bg }}
                  >
                    <Text
                      className="text-[11px] font-bold"
                      style={{ color: color.fg }}
                      numberOfLines={2}
                    >
                      {c.name}
                    </Text>
                    {c.room ? (
                      <Text className="text-[10px]" style={{ color: color.fg }} numberOfLines={1}>
                        {c.room}
                      </Text>
                    ) : null}
                  </Pressable>
                );
              })}
          </View>
        ))}
      </View>
    </View>
  );
}

function AssignmentRow({
  item,
  courseName,
  onToggle,
  onPress,
}: {
  item: Assignment;
  courseName?: string;
  onToggle: () => void;
  onPress: () => void;
}) {
  const now = new Date();
  const days = daysUntil(item.due_at, now);
  return (
    <View className="flex-row items-center py-3" testID={`assignment-${item.id}`}>
      <Pressable
        accessibilityRole="checkbox"
        accessibilityState={{ checked: item.done }}
        accessibilityLabel={`${item.title} 완료`}
        hitSlop={8}
        onPress={onToggle}
        className={`mr-3 h-6 w-6 items-center justify-center rounded-md ${item.done ? 'bg-blue-500' : 'border-2 border-gray-300'}`}
      >
        {item.done ? <Text className="text-xs font-bold text-white">✓</Text> : null}
      </Pressable>
      <Pressable className="flex-1" onPress={onPress}>
        <Text
          className={`text-base font-medium ${item.done ? 'text-gray-400 line-through' : 'text-gray-900'}`}
          numberOfLines={1}
        >
          {item.title}
        </Text>
        <Text className="mt-0.5 text-sm text-gray-500">
          {[courseName, formatDateTime(item.due_at)].filter(Boolean).join(' · ')}
        </Text>
      </Pressable>
      {item.done ? (
        <Badge label="완료" />
      ) : (
        <Badge
          label={formatDday(item.due_at, now)}
          tone={days < 0 ? 'gray' : days <= 1 ? 'red' : 'blue'}
        />
      )}
    </View>
  );
}

export default function TimetableScreen() {
  const router = useRouter();
  const courses = useCourses();
  const assignments = useAssignments();
  const save = useSaveAssignment();

  const toggleDone = (a: Assignment) =>
    save.mutate(
      { id: a.id, body: { done: !a.done } },
      { onError: (e) => Alert.alert('바꾸지 못했어요', errorMessage(e)) },
    );

  return (
    <Screen
      refreshing={courses.isRefetching || assignments.isRefetching}
      onRefresh={() => {
        void courses.refetch();
        void assignments.refetch();
      }}
    >
      <Header title="시간표" />
      <Card>
        <CardTitle
          title="이번 주"
          action={
            <Button
              testID="add-course"
              label="+ 수업"
              variant="secondary"
              small
              onPress={() => router.push('/timetable/course')}
            />
          }
        />
        {courses.isPending ? (
          <Loading />
        ) : courses.isError ? (
          <ErrorView error={courses.error} onRetry={() => void courses.refetch()} />
        ) : courses.data.length === 0 ? (
          <Empty title="등록된 수업이 없어요" description="+ 수업으로 시간표를 채워 보세요" />
        ) : (
          <WeekGrid
            courses={courses.data}
            onPress={(c) =>
              router.push({ pathname: '/timetable/course', params: { id: String(c.id) } })
            }
          />
        )}
      </Card>

      <Card>
        <CardTitle
          title="과제"
          action={
            <Button
              testID="add-assignment"
              label="+ 과제"
              variant="secondary"
              small
              onPress={() => router.push('/timetable/assignment')}
            />
          }
        />
        {assignments.isPending ? (
          <Loading />
        ) : assignments.isError ? (
          <ErrorView error={assignments.error} onRetry={() => void assignments.refetch()} />
        ) : assignments.data.length === 0 ? (
          <Empty title="과제가 없어요" />
        ) : (
          sortAssignments(assignments.data).map((a) => (
            <AssignmentRow
              key={a.id}
              item={a}
              courseName={courses.data?.find((c) => c.id === a.course_id)?.name}
              onToggle={() => toggleDone(a)}
              onPress={() =>
                router.push({ pathname: '/timetable/assignment', params: { id: String(a.id) } })
              }
            />
          ))
        )}
        <Button
          testID="school-import"
          label="학교에서 과제 가져오기"
          variant="secondary"
          small
          className="mt-2"
          onPress={() => router.push('/school-import')}
        />
      </Card>
    </Screen>
  );
}
