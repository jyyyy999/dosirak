import { Tabs } from 'expo-router';

export default function TabsLayout() {
  return (
    <Tabs>
      <Tabs.Screen name="index" options={{ title: '홈' }} />
      <Tabs.Screen name="agents" options={{ title: '에이전트' }} />
      <Tabs.Screen name="ledger" options={{ title: '가계부' }} />
      <Tabs.Screen name="timetable" options={{ title: '시간표' }} />
      <Tabs.Screen name="settings" options={{ title: '설정' }} />
    </Tabs>
  );
}
