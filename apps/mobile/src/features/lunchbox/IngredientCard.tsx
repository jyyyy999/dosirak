import { Text } from 'react-native';
import { Card } from '@/components/ui';
import { icon } from './catalog';

/** 조립 화면과 말로 만들기 미리보기가 함께 쓰는 재료 카드. */
export function IngredientCard({
  iconKey,
  category,
  displayName,
  summary,
  errors = [],
}: {
  iconKey?: string;
  category?: string;
  displayName?: string;
  summary: string;
  errors?: string[];
}) {
  return (
    <Card>
      <Text>
        {icon(iconKey ?? '')} {category} · {displayName}
      </Text>
      <Text>{summary}</Text>
      {errors.map((e, i) => (
        <Text key={i} style={{ color: 'red' }}>
          {e}
        </Text>
      ))}
    </Card>
  );
}
