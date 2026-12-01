import { ApiError } from '@/api/client';

import * as api from '../api';

function jsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  } as Response;
}

const fetchMock = jest.fn<Promise<Response>, [string, RequestInit?]>();

beforeEach(() => {
  fetchMock.mockReset();
  globalThis.fetch = fetchMock as unknown as typeof fetch;
});

describe('서버 응답', () => {
  it.each([404, 501])('%i 응답은 화면에서 처리할 오류로 전달한다', async (status) => {
    fetchMock.mockResolvedValue(jsonResponse(status, { detail: '요청 실패' }));
    await expect(api.listAgents()).rejects.toMatchObject({ status, detail: '요청 실패' });
  });

  it('구현된 API는 서버 응답을 쓴다', async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, [{ id: 7, name: '서버 수업' }]));
    await expect(api.listCourses()).resolves.toEqual([{ id: 7, name: '서버 수업' }]);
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
