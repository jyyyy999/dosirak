import IconPlus from '@tabler/icons-react-native/IconPlus';
import { LinearGradient } from 'expo-linear-gradient';
import type { ComponentType } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { Press } from './Press';

import { palette, tabBar, tabBarSpace, useInsets } from '@/theme';

import { GlassBar } from './GlassBar';

export type TabIcon = ComponentType<{ size?: number; color?: string; strokeWidth?: number }>;
export type TabItem = { name: string; title: string; Icon: TabIcon };

const RADIUS = tabBar.height / 2;
const INNER = 5;

/** 떠 있는 바 아래로 내용이 배경색으로 옅게 사라지는 높이(바 위로 더 올라가는 부분). */
export const FADE_EXTRA = 24;

/**
 * 화면 아래에 떠 있는 유리 탭 캡슐(높이 62, 좌우 20, 아래 26 + 안전 영역) + 오른쪽 유리 원 "＋".
 * 선택된 탭은 옅은 파랑 캡슐 + 파랑 아이콘·글자. 탭 이동 규칙(이벤트·navigate)은 부르는 쪽이 정한다.
 */
export function FloatingTabBar({
  tabs,
  active,
  onSelect,
  onAdd,
}: {
  tabs: readonly TabItem[];
  active: string | undefined;
  onSelect: (name: string) => void;
  onAdd: () => void;
}) {
  const insets = useInsets();
  const space = tabBarSpace(insets.bottom);
  return (
    <View pointerEvents="box-none" style={[styles.root, { height: space + FADE_EXTRA }]}>
      <LinearGradient
        pointerEvents="none"
        colors={[palette.fadeClear, palette.grouped]}
        locations={[0, 0.55]}
        style={StyleSheet.absoluteFill}
      />
      <View
        pointerEvents="box-none"
        style={[styles.row, { bottom: tabBar.bottom + insets.bottom }]}
      >
        <GlassBar
          testID="tab-bar"
          radius={RADIUS}
          style={styles.capsule}
          contentStyle={styles.capsuleContent}
        >
          {tabs.map((tab) => {
            const focused = tab.name === active;
            const color = focused ? palette.accent : palette.label;
            return (
              <Pressable
                key={tab.name}
                testID={`tab-${tab.name}`}
                accessibilityRole="tab"
                accessibilityLabel={tab.title}
                accessibilityState={{ selected: focused }}
                onPress={() => onSelect(tab.name)}
                style={[styles.tab, focused ? styles.tabFocused : null]}
              >
                <tab.Icon size={24} color={color} strokeWidth={focused ? 2 : 1.7} />
                <Text
                  className={`text-footnote font-semibold ${focused ? 'text-accent' : 'text-label'}`}
                >
                  {tab.title}
                </Text>
              </Pressable>
            );
          })}
        </GlassBar>
        <GlassBar radius={RADIUS} style={styles.add}>
          <Press
            testID="tab-add"
            accessibilityRole="button"
            accessibilityLabel="새로 적기"
            onPress={onAdd}
            style={styles.addButton}
            pressedStyle={{ opacity: 0.6 }}
          >
            <IconPlus size={28} color={palette.accent} strokeWidth={2.2} />
          </Press>
        </GlassBar>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { position: 'absolute', left: 0, right: 0, bottom: 0 },
  row: {
    position: 'absolute',
    left: tabBar.side,
    right: tabBar.side,
    height: tabBar.height,
    flexDirection: 'row',
    gap: tabBar.gap,
  },
  capsule: { flex: 1, height: tabBar.height },
  capsuleContent: { flexDirection: 'row', padding: INNER },
  tab: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: RADIUS - INNER,
  },
  tabFocused: { backgroundColor: palette.accentSoft },
  add: { width: tabBar.height, height: tabBar.height },
  addButton: { flex: 1, alignItems: 'center', justifyContent: 'center' },
});
