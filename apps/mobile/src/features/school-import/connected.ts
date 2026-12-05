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
