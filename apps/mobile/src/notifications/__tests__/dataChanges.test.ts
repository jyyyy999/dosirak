import { QueryClient } from '@tanstack/react-query';

import { subscribeDataChanges } from '../dataChanges';

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

it('기록·에이전트 쿼리가 새로 받아지면 모아서 한 번 부른다. 다른 쿼리는 무시한다', async () => {
  const client = new QueryClient();
  const callback = jest.fn();
  const unsubscribe = subscribeDataChanges(client, callback, 1000);

  await client.fetchQuery({ queryKey: ['collections', 7, 'records'], queryFn: () => [1] });
  await client.fetchQuery({ queryKey: ['agents', 1], queryFn: () => ({}) });
  await client.fetchQuery({ queryKey: ['transactions', '2026-12'], queryFn: () => [] });
  expect(callback).not.toHaveBeenCalled();
  jest.advanceTimersByTime(1000);
  expect(callback).toHaveBeenCalledTimes(1);

  await client.fetchQuery({ queryKey: ['transactions', '2026-11'], queryFn: () => [] });
  jest.advanceTimersByTime(1000);
  expect(callback).toHaveBeenCalledTimes(1);

  unsubscribe();
  await client.fetchQuery({ queryKey: ['collections', 8], queryFn: () => [], staleTime: 0 });
  jest.advanceTimersByTime(1000);
  expect(callback).toHaveBeenCalledTimes(1);
  client.clear();
});
