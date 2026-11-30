import * as SecureStore from 'expo-secure-store';

const TOKEN_KEY = 'dosirak.deviceToken';

/** 익명 기기 토큰 저장소(SecureStore). 토큰은 서버 POST /auth/device가 발급한다. */
export function getStoredToken(): Promise<string | null> {
  return SecureStore.getItemAsync(TOKEN_KEY);
}

export function storeToken(token: string): Promise<void> {
  return SecureStore.setItemAsync(TOKEN_KEY, token);
}

export function clearStoredToken(): Promise<void> {
  return SecureStore.deleteItemAsync(TOKEN_KEY);
}
