import { useRouter } from 'expo-router';
import { Pressable, Text, View } from 'react-native';

import { GroupedScroll, LargeTitle, ListRow, Section } from '@/components/ios';
import { ErrorView, Loading } from '@/components/ui';
import { useCourses } from '@/features/queries';
import type { Course } from '@/features/types';
import { formatClock, seoulParts, WEEKDAY_KO } from '@/lib/format';
import { blockPosition, courseColor, gridRange } from '@/lib/timetable';
import { hairline, palette } from '@/theme';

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
              className={`text-footnote font-semibold ${d === today ? 'text-accent' : 'text-secondary'}`}
            >
              {WEEKDAY_KO[d]}
            </Text>
          </View>
        ))}
      </View>
      <View className="flex-row">
        <View style={{ width: TIME_COL }}>
          {hours.map((h) => (
            <Text
              key={h}
              className="text-footnote text-secondary"
              style={{ height: HOUR_HEIGHT, fontVariant: ['tabular-nums'] }}
            >
              {h}
            </Text>
          ))}
        </View>
        {days.map((d) => (
          <View
            key={d}
            className="flex-1"
            style={{
              height: hours.length * HOUR_HEIGHT,
              borderLeftWidth: hairline,
              borderColor: palette.separator,
            }}
          >
            {hours.map((h) => (
              <View
                key={h}
                style={{
                  height: HOUR_HEIGHT,
                  borderTopWidth: hairline,
                  borderColor: palette.separator,
                }}
              />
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

/** 수업 시간표(기록 탭 안). 과제는 과제 화면으로 옮겼다. */
export default function TimetableScreen() {
  const router = useRouter();
  const courses = useCourses();

  return (
    <View className="flex-1 bg-grouped">
      <GroupedScroll refreshing={courses.isRefetching} onRefresh={() => void courses.refetch()}>
        <LargeTitle title="수업 시간표" belowHeader />
        <Section
          header="이번 주"
          footer={courses.data?.length === 0 ? '수업 추가로 시간표를 채워 보세요' : undefined}
        >
          {courses.isPending ? (
            <View className="py-3">
              <Loading />
            </View>
          ) : courses.isError ? (
            <View className="px-4 py-3">
              <ErrorView error={courses.error} onRetry={() => void courses.refetch()} />
            </View>
          ) : courses.data.length > 0 ? (
            <View className="px-3 py-3">
              <WeekGrid
                courses={courses.data}
                onPress={(c) =>
                  router.push({ pathname: '/timetable/course', params: { id: String(c.id) } })
                }
              />
            </View>
          ) : null}
          <ListRow
            testID="add-course"
            title="수업 추가"
            tone="accent"
            onPress={() => router.push('/timetable/course')}
          />
        </Section>
      </GroupedScroll>
    </View>
  );
}
