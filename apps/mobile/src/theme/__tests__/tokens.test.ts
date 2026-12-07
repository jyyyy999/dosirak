import { palette, tabBarSpace } from '@/theme';

// tailwind 설정은 Node가 그대로 읽는 CommonJS라 require로 불러온다.
// eslint-disable-next-line @typescript-eslint/no-require-imports
const tailwind = require('../../../tailwind.config.js') as {
  theme: { extend: { colors: Record<string, string> } };
};

const kebab = (key: string) => key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

describe('화면 토큰', () => {
  it('tailwind 색 이름이 tokens.ts 값과 같다', () => {
    const colors = tailwind.theme.extend.colors;
    for (const [name, value] of Object.entries(colors)) {
      const key = Object.keys(palette).find((k) => kebab(k) === name);
      expect(key).toBeDefined();
      expect(palette[key as keyof typeof palette]).toBe(value);
    }
  });

  it('RULES.md 토큰표 값을 지킨다', () => {
    expect(palette.grouped).toBe('#F2F2F7');
    expect(palette.separator).toBe('rgba(60,60,67,0.18)');
    expect(palette.accent).toBe('#0066D6');
    expect(palette.accentFill).toBe('#007AFF');
    expect(palette.danger).toBe('#D70015');
    expect(palette.toggle).toBe('#34C759');
  });

  it('탭 바 공간은 아래 26 + 안전 영역 + 높이 62', () => {
    expect(tabBarSpace(0)).toBe(88);
    expect(tabBarSpace(34)).toBe(122);
  });
});
