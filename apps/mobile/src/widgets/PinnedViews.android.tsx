import { Text } from '@expo/ui/jetpack-compose';
import { createWidget } from 'expo-widgets';

function PinnedViews(props: { text: string }) {
  'widget';
  return <Text>{props.text}</Text>;
}

export default createWidget('PinnedViews', PinnedViews, { text: '고정한 보기가 없습니다.' });
