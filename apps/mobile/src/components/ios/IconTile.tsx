import type { ComponentType } from 'react';
import { View } from 'react-native';

import { palette, radius, space, tile, type TileColor } from '@/theme';

export type LineIcon = ComponentType<{ size?: number; color?: string; strokeWidth?: number }>;

const SIZE = space.rowIconSize;

/** 설정 앱 스타일 왼쪽 색 아이콘 사각형(30pt, 모서리 8, 흰 선 아이콘). */
export function IconTile({ Icon, color }: { Icon: LineIcon; color: TileColor }) {
  return (
    <View
      style={{
        width: SIZE,
        height: SIZE,
        borderRadius: radius.tile,
        backgroundColor: tile[color],
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      <Icon size={19} color={palette.surface} strokeWidth={2} />
    </View>
  );
}

/** 지출 분류 같은 색 점(10pt). */
export function ColorDot({ color }: { color: TileColor }) {
  return <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: tile[color] }} />;
}
