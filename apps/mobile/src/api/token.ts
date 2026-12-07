import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SecureStore from 'expo-secure-store';

const TOKEN_KEY = 'dosirak.deviceToken';
/**
 * 이 폰이 한 번이라도 서버에 연결된 적 있는지. 토큰을 못 읽었을 때 "처음 실행"과 "토큰을 잃음"을 구분한다.
 * 토큰 자체는 담지 않는다.
 */
const SEEN_KEY = 'dosirak.deviceSeen.v1';

/** 익명 기기 토큰 저장소(SecureStore). 토큰은 서버 POST /auth/device가 발급한다. */
export function getStoredToken(): Promise<string | null> {
  return SecureStore.getItemAsync(TOKEN_KEY);
}

export async function storeToken(token: string): Promise<void> {
  await SecureStore.setItemAsync(TOKEN_KEY, token);
  await AsyncStorage.setItem(SEEN_KEY, '1');
}

export function clearStoredToken(): Promise<void> {
  return SecureStore.deleteItemAsync(TOKEN_KEY);
}

export async function hasConnectedBefore(): Promise<boolean> {
  try {
    return (await AsyncStorage.getItem(SEEN_KEY)) === '1';
  } catch {
    return false;
  }
}

/** "새로 시작"을 고른 경우에만: 이 폰의 연결 기록을 지운다(서버의 이전 기록은 남는다). */
export async function forgetDevice(): Promise<void> {
  await SecureStore.deleteItemAsync(TOKEN_KEY);
  await AsyncStorage.removeItem(SEEN_KEY);
}
