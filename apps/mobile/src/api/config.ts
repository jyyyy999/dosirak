/** 백엔드 주소. 실기기에서는 PC의 LAN IP로 바꾼다(apps/mobile/.env의 EXPO_PUBLIC_API_URL). */
export const API_URL: string = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';
