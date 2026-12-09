import IconNotebook from '@tabler/icons-react-native/IconNotebook';
import IconSettings from '@tabler/icons-react-native/IconSettings';
import IconSun from '@tabler/icons-react-native/IconSun';
import { Tabs } from 'expo-router';

import { FloatingTabBar, StatusBarBackdrop, type TabItem } from '@/components/ios';
import { useOpenQuickEntry } from '@/features/quickEntry';
import { TabBarInsetProvider, tabBarSpace, useInsets } from '@/theme';

/** 탭은 셋(오늘 / 기록 / 설정). 기록 탭 화면 파일은 기존 냉장고(fridge) 라우트를 그대로 쓴다. */
const TABS: readonly TabItem[] = [
  { name: 'index', title: '오늘', Icon: IconSun },
  { name: 'fridge', title: '기록', Icon: IconNotebook },
  { name: 'settings', title: '설정', Icon: IconSettings },
];

export default function TabsLayout() {
  const insets = useInsets();
  const openQuickEntry = useOpenQuickEntry();
  return (
    <TabBarInsetProvider value={tabBarSpace(insets.bottom)}>
      <Tabs
        screenOptions={{ headerShown: false }}
        tabBar={({ state, emitter, navigateToTab }) => {
          const current = state.routes[state.index]?.name;
          return (
            <>
              <StatusBarBackdrop />
              <FloatingTabBar
                tabs={TABS}
                active={current}
                onAdd={openQuickEntry}
                onSelect={(name) => {
                  // 기본 탭 바와 같은 규칙: tabPress를 알리고, 막히지 않았으면 그 탭으로.
                  const route = state.routes.find((r) => r.name === name);
                  if (!route) return;
                  const event = emitter.emit({
                    type: 'tabPress',
                    target: route.key,
                    canPreventDefault: true,
                  });
                  if (current !== name && !event.defaultPrevented) navigateToTab(route.key);
                }}
              />
            </>
          );
        }}
      >
        {TABS.map((tab) => (
          <Tabs.Screen key={tab.name} name={tab.name} options={{ title: tab.title }} />
        ))}
      </Tabs>
    </TabBarInsetProvider>
  );
}
