export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : `API 오류 (${status})`);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}
