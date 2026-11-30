import { validateAssignment, validateCourse, validateManualTransaction } from '../forms';

describe('validateManualTransaction', () => {
  const base = {
    amount: '12,000',
    merchant: ' 학생식당 ',
    date: '2026-11-30',
    time: '12:30',
    category: '식비',
    paymentMethod: '',
    memo: '',
    refund: false,
  };

  it('원 단위 정수와 UTC 시각으로 바꾼다', () => {
    expect(validateManualTransaction(base)).toEqual({
      ok: true,
      value: {
        occurred_at: '2026-11-30T03:30:00.000Z',
        amount: 12000,
        merchant: '학생식당',
        category: '식비',
        payment_method: null,
        memo: null,
      },
    });
  });

  it('취소·환불은 음수', () => {
    const result = validateManualTransaction({ ...base, refund: true });
    expect(result.ok && result.value.amount).toBe(-12000);
  });

  it('빈 값과 잘못된 날짜를 알려준다', () => {
    const result = validateManualTransaction({
      ...base,
      amount: '',
      merchant: '',
      date: '2026-02-30',
    });
    expect(result.ok).toBe(false);
    expect(!result.ok && Object.keys(result.errors).sort()).toEqual(['amount', 'date', 'merchant']);
  });
});

describe('validateCourse', () => {
  it('끝나는 시간이 시작보다 늦어야 한다', () => {
    const result = validateCourse({
      name: '자료구조',
      weekday: 0,
      start: '10:00',
      end: '9:00',
      room: '',
      notifyBeforeMin: '10',
    });
    expect(!result.ok && result.errors.end).toBe('끝나는 시간이 시작보다 늦어야 해요');
  });

  it('수업 알림은 180분 전까지만', () => {
    const result = validateCourse({
      name: '자료구조',
      weekday: 0,
      start: '09:00',
      end: '10:00',
      room: '',
      notifyBeforeMin: '240',
    });
    expect(!result.ok && result.errors.notifyBeforeMin).toBe(
      '수업 알림은 0~180분 전까지 설정할 수 있어요',
    );
  });

  it('서버 형식(HH:MM:SS)으로 바꾼다', () => {
    const result = validateCourse({
      name: '자료구조',
      weekday: 2,
      start: '9:00',
      end: '10:15',
      room: ' 공학관 ',
      notifyBeforeMin: '15',
    });
    expect(result).toEqual({
      ok: true,
      value: {
        name: '자료구조',
        weekday: 2,
        start_time: '09:00:00',
        end_time: '10:15:00',
        room: '공학관',
        notify_before_min: 15,
      },
    });
  });
});

describe('validateAssignment', () => {
  it('마감 시각을 UTC로 바꾼다', () => {
    const result = validateAssignment({
      title: '과제',
      courseId: 3,
      dueDate: '2026-12-01',
      dueTime: '23:59',
    });
    expect(result.ok && result.value.due_at).toBe('2026-12-01T14:59:00.000Z');
  });
});
