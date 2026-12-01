/** primary_field 중심의 기록 리스트(Asia/Seoul 날짜별로 묶음). */
import { Text, View } from 'react-native';

import { Button, Card, Empty, Row } from '@/components/ui';

import { groupRecordsByDate } from '../schema';
import type { CollectionSpec, RecordOut } from '../types';

export function RecordList({
  spec,
  records,
  onPressRecord,
  hasMore,
  loadingMore,
  onLoadMore,
  now,
}: {
  spec: CollectionSpec;
  records: RecordOut[];
  onPressRecord?: (recordId: number) => void;
  hasMore?: boolean;
  loadingMore?: boolean;
  onLoadMore?: () => void;
  now?: Date;
}) {
  if (records.length === 0) {
    return (
      <Card>
        <Empty title="아직 기록이 없어요" description="위에서 한 줄로 적거나 직접 추가해 보세요" />
      </Card>
    );
  }
  const sections = groupRecordsByDate(spec, records, now);
  return (
    <View className="gap-3" testID="record-list">
      {sections.map((section) => (
        <Card key={section.key} testID={`record-section-${section.key}`}>
          <Text className="mb-1 text-sm font-semibold text-gray-500">{section.title}</Text>
          {section.items.map((item) => (
            <Row
              key={item.id}
              testID={`record-${item.id}`}
              title={item.title}
              subtitle={item.subtitle}
              onPress={onPressRecord ? () => onPressRecord(item.id) : undefined}
              right={<Text className="text-sm text-gray-400">{item.time}</Text>}
            />
          ))}
        </Card>
      ))}
      {hasMore ? (
        <Button
          label="더 보기"
          variant="secondary"
          loading={loadingMore}
          onPress={() => onLoadMore?.()}
        />
      ) : null}
    </View>
  );
}
