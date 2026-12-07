/**
 * 떠 있는 탭 바가 가리는 화면 아래 높이. 탭 레이아웃이 값을 넣고, 탭 안 화면의 ScrollView가
 * 그만큼 아래 여백을 둔다. 탭 밖(스택으로 올라온 화면)은 기본값 0이라 영향이 없다.
 */
import { createContext, useContext, type ReactNode } from 'react';

import { tabBar } from './tokens';

const TabBarInsetContext = createContext(0);

/** 기기 아래 안전 영역(insetBottom)까지 더한, 탭 바 윗면에서 화면 바닥까지의 높이. */
export function tabBarSpace(insetBottom: number): number {
  return tabBar.bottom + insetBottom + tabBar.height;
}

export function TabBarInsetProvider({ value, children }: { value: number; children: ReactNode }) {
  return <TabBarInsetContext.Provider value={value}>{children}</TabBarInsetContext.Provider>;
}

export function useTabBarInset(): number {
  return useContext(TabBarInsetContext);
}
