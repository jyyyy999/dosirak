import { readdirSync, readFileSync, statSync } from 'fs';
import { join } from 'path';

/**
 * NativeWind가 감싼 Pressable은 실기기에서 함수 style({ pressed })을 버린다(Jest에서는 안 보인다).
 * 그래서 소스에 그런 코드가 다시 생기지 않게 막는다. 눌림 스타일은 <Press pressedStyle>을 쓴다.
 */
function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (name === 'node_modules' || name === '__tests__') return [];
    if (statSync(path).isDirectory()) return files(path);
    return /\.tsx?$/.test(name) ? [path] : [];
  });
}

it('Pressable에 함수 style을 쓰지 않는다', () => {
  const root = join(__dirname, '..', '..', '..', '..');
  const offenders = [...files(join(root, 'src')), ...files(join(root, 'app'))].filter((path) =>
    /style=\{\s*\(\s*\{\s*pressed/.test(readFileSync(path, 'utf8')),
  );
  expect(offenders).toEqual([]);
});
