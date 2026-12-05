/** 학교별 가져오기 어댑터 목록. 새 학교는 adapters/에 어댑터를 만들고 여기에 넣는다. */
import { syuEclass } from './adapters/syuEclass';
import type { SchoolAdapter } from './types';

export const SCHOOL_ADAPTERS: readonly SchoolAdapter[] = [syuEclass];

export function getSchoolAdapter(id: string | undefined): SchoolAdapter | undefined {
  return SCHOOL_ADAPTERS.find((adapter) => adapter.id === id);
}
