import { Children, createContext, isValidElement, useContext, type ReactNode } from 'react';
import { Text, View } from 'react-native';

import { hairline, palette, radius, space } from '@/theme';

/** 그룹 안 줄이 자기 아래 구분선을 그릴지(마지막 줄은 그리지 않는다). */
const RowPositionContext = createContext<{ last: boolean }>({ last: true });

export function useRowPosition() {
  return useContext(RowPositionContext);
}

/**
 * 흰 그룹 목록(inset grouped). 머리말 15 semibold, 그룹은 좌우 16·모서리 26, 꼬리말 13 회색.
 * 화면 ScrollView에는 좌우 여백을 두지 않는다(여백은 여기서 맞춘다).
 */
export function Section({
  header,
  footer,
  children,
  testID,
}: {
  header?: string;
  footer?: ReactNode;
  children: ReactNode;
  testID?: string;
}) {
  const rows = Children.toArray(children).filter(isValidElement);
  return (
    <View testID={testID} style={{ marginBottom: space.section }}>
      {header ? (
        <Text
          accessibilityRole="header"
          className="mb-1.5 text-sub font-semibold text-header"
          style={{ paddingHorizontal: space.headerInset }}
        >
          {header}
        </Text>
      ) : null}
      {rows.length > 0 ? (
        <View
          className="overflow-hidden bg-surface"
          style={{ marginHorizontal: space.groupInset, borderRadius: radius.group }}
        >
          {rows.map((row, i) => (
            <RowPositionContext.Provider key={row.key ?? i} value={{ last: i === rows.length - 1 }}>
              {row}
            </RowPositionContext.Provider>
          ))}
        </View>
      ) : null}
      {footer ? (
        typeof footer === 'string' ? (
          <Text
            className="mt-1.5 text-footnote text-secondary"
            style={{ paddingHorizontal: space.headerInset }}
          >
            {footer}
          </Text>
        ) : (
          <View className="mt-1.5" style={{ paddingHorizontal: space.headerInset }}>
            {footer}
          </View>
        )
      ) : null}
    </View>
  );
}

/** 줄 아래 구분선. 본문 시작 위치(left)부터 오른쪽 끝까지. */
export function Separator({ left, testID }: { left: number; testID?: string }) {
  return (
    <View
      testID={testID}
      pointerEvents="none"
      style={{
        position: 'absolute',
        left,
        right: 0,
        bottom: 0,
        height: hairline,
        backgroundColor: palette.separator,
      }}
    />
  );
}
