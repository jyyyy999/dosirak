import AsyncStorage from '@react-native-async-storage/async-storage';

import { getLastImports, markSchoolImported } from '../connected';
import { lastImportText } from '../status';

describe('학교 마지막으로 가져온 때', () => {
  beforeEach(() => AsyncStorage.clear());

  it('학교별로 시각만 저장하고, 깨진 값은 빈 것으로 읽는다', async () => {
    await markSchoolImported('syu', new Date('2026-12-07T05:05:00Z'));
    await markSchoolImported('other', new Date('2026-12-06T00:00:00Z'));
    expect(await getLastImports()).toEqual({
      syu: '2026-12-07T05:05:00.000Z',
      other: '2026-12-06T00:00:00.000Z',
    });
    await AsyncStorage.setItem('dosirak.schoolImport.lastImport.v1', '[1,2]');
    expect(await getLastImports()).toEqual({});
  });

  it('오늘이면 시각만, 아니면 날짜와 시각(서울)', () => {
    const now = new Date('2026-12-07T10:00:00Z');
    expect(lastImportText('2026-12-07T05:05:00Z', now)).toBe('14:05');
    expect(lastImportText('2026-12-05T05:05:00Z', now)).toBe('12월 5일 14:05');
  });
});
