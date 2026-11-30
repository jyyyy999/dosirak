/**
 * 시스템이 앱을 여는 경로를 라우터에 넘기기 전에 바꾼다.
 * expo-share-intent는 공유가 들어오면 dosirak://dataUrl=... 로 앱을 여는데, 이건 화면 경로가 아니므로
 * 홈으로 보내고 실제 처리는 ShareIntentRoot(src/share)가 결제 문자 화면으로 옮긴다.
 */
export function redirectSystemPath({ path }: { path: string; initial: boolean }): string {
  if (path.includes('dataUrl=')) {
    return '/';
  }
  return path;
}
