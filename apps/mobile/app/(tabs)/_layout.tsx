import { Tabs } from 'expo-router';
import { Text } from 'react-native';

import { colors } from '@/components/theme';

function TabIcon({ emoji, focused }: { emoji: string; focused: boolean }) {
  return <Text style={{ fontSize: 20, opacity: focused ? 1 : 0.4 }}>{emoji}</Text>;
}

const TABS = [
  { name: 'index', title: '오늘', emoji: '🏠' },
  { name: 'lunchboxes', title: '도시락', emoji: '🍱' },
  { name: 'fridge', title: '냉장고', emoji: '🧊' },
  { name: 'settings', title: '설정', emoji: '⚙️' },
] as const;

export default function TabsLayout() {
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.text,
        tabBarInactiveTintColor: colors.muted,
        tabBarStyle: { borderTopColor: colors.border, backgroundColor: colors.white },
        tabBarLabelStyle: { fontSize: 11, fontWeight: '600' },
      }}
    >
      {(['agents', 'ledger', 'timetable'] as const).map((name) => (
        <Tabs.Screen key={name} name={name} options={{ href: null }} />
      ))}
      {TABS.map((tab) => (
        <Tabs.Screen
          key={tab.name}
          name={tab.name}
          options={{
            title: tab.title,
            tabBarIcon: ({ focused }) => <TabIcon emoji={tab.emoji} focused={focused} />,
          }}
        />
      ))}
    </Tabs>
  );
}
