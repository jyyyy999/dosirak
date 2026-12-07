/**
 * 이 폰에서 학교 화면을 한 번이라도 읽은 적이 있는지(학교 연결 끊기 버튼을 보일지) 기억한다.
 * 학교 id만 저장한다. 쿠키·로그인 정보는 저장하지 않는다.
 */
import AsyncStorage from '@react-native-async-storage/async-storage';

export const SCHOOL_CONNECTED_KEY = 'dosirak.schoolImport.connected.v1';

async function readIds(): Promise<string[]> {
  try {
    const raw = await AsyncStorage.getItem(SCHOOL_CONNECTED_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === 'string') : [];
  } catch {
    return [];
  }
}

export async function getConnectedSchools(): Promise<string[]> {
  return readIds();
}

export async function markSchoolConnected(id: string): Promise<void> {
  const ids = await readIds();
  if (ids.includes(id)) return;
  await AsyncStorage.setItem(SCHOOL_CONNECTED_KEY, JSON.stringify([...ids, id]));
}

export async function markSchoolDisconnected(id: string): Promise<void> {
  const ids = await readIds();
  await AsyncStorage.setItem(SCHOOL_CONNECTED_KEY, JSON.stringify(ids.filter((v) => v !== id)));
}

/** 학교별 마지막으로 가져온(저장한) 때. 학교 id → ISO 시각. 이 폰에만 둔다. */
export const SCHOOL_LAST_IMPORT_KEY = 'dosirak.schoolImport.lastImport.v1';

export async function getLastImports(): Promise<Record<string, string>> {
  try {
    const raw = await AsyncStorage.getItem(SCHOOL_LAST_IMPORT_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : {};
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    return Object.fromEntries(
      Object.entries(parsed).filter((e): e is [string, string] => typeof e[1] === 'string'),
    );
  } catch {
    return {};
  }
}

export async function markSchoolImported(id: string, at: Date = new Date()): Promise<void> {
  const all = await getLastImports();
  await AsyncStorage.setItem(
    SCHOOL_LAST_IMPORT_KEY,
    JSON.stringify({ ...all, [id]: at.toISOString() }),
  );
}
