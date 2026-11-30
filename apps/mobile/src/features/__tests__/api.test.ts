import { ApiError } from '@/api/client';

import * as api from '../api';
import { resetMockDb } from '../mocks';
import { batchFromRun } from '../pendingStore';

function jsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  } as Response;
}

const fetchMock = jest.fn<Promise<Response>, [string, RequestInit?]>();

beforeEach(() => {
  resetMockDb();
  fetchMock.mockReset();
  globalThis.fetch = fetchMock as unknown as typeof fetch;
});

describe('mockable fallback', () => {
  it('501이면 목업 데이터를 쓴다', async () => {
    fetchMock.mockResolvedValue(jsonResponse(501, { detail: '아직 구현되지 않았습니다(W6).' }));
    const courses = await api.listCourses();
    expect(courses.length).toBeGreaterThan(0);
  });

  it('라우트가 없어 404 "Not Found"여도 목업을 쓴다', async () => {
    fetchMock.mockResolvedValue(jsonResponse(404, { detail: 'Not Found' }));
    await expect(api.listAssignments()).resolves.toEqual(expect.any(Array));
  });

  it('리소스 404·422 같은 진짜 오류는 그대로 던진다', async () => {
    fetchMock.mockResolvedValue(jsonResponse(404, { detail: '수업을 찾을 수 없습니다.' }));
    await expect(api.listCourses()).rejects.toBeInstanceOf(ApiError);
  });

  it('구현된 API는 서버 응답을 쓴다', async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, [{ id: 7, name: '서버 수업' }]));
    await expect(api.listCourses()).resolves.toEqual([{ id: 7, name: '서버 수업' }]);
  });

  it('만든 에이전트는 목록·상세 목업에 남고, 목업 실행은 결제 문자를 pending으로 돌려준다', async () => {
    const detail = {
      id: 1,
      name: '가계부',
      template_key: 'ledger',
      current_version_id: 10,
      enabled: true,
      created_at: '2026-11-30T00:00:00Z',
      current_version: 1,
      config: { name: '가계부' },
    };
    fetchMock.mockResolvedValueOnce(jsonResponse(201, detail));
    await api.createAgent({ template_key: 'ledger' });

    fetchMock.mockResolvedValue(jsonResponse(501, { detail: '아직 구현되지 않았습니다(W1).' }));
    await expect(api.listAgents()).resolves.toEqual([
      expect.objectContaining({ id: 1, name: '가계부' }),
    ]);
    const run = await api.runAgent(1, {
      sms_text: '[Web발신]\nOO카드 승인\n12,000원 일시불\n학생식당\n\n광고 문자입니다',
    });
    const batch = batchFromRun(run);
    expect(batch.candidates).toEqual([
      expect.objectContaining({ amount: 12000, merchant: '학생식당', source: 'sms' }),
    ]);
    expect(batch.failures).toEqual([{ message_index: 1, reason: '금액을 찾지 못했어요' }]);
  });
});

describe('errorMessage', () => {
  it('서버 detail 문자열을 그대로, 네트워크 오류는 연결 안내', () => {
    expect(api.errorMessage(new ApiError(400, '이미 현재 버전입니다.'))).toBe(
      '이미 현재 버전입니다.',
    );
    expect(api.errorMessage(new TypeError('Network request failed'))).toBe(
      '인터넷 연결을 확인해 주세요.',
    );
  });
});
