/**
 * Shape of the `error` envelope returned by every Samvad API error response
 * (OpenAPI `ErrorResponse` schema). Centralizing this means UI code never has
 * to know the wire format.
 */
export interface ApiErrorPayload {
  code: string;
  message: string;
  details?: Record<string, unknown> | null;
  request_id: string;
}

/** Thrown by the API client for any non-2xx response. */
export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly requestId: string;
  readonly details: Record<string, unknown> | null;

  constructor(status: number, payload: ApiErrorPayload) {
    super(payload.message);
    this.name = "ApiError";
    this.status = status;
    this.code = payload.code;
    this.requestId = payload.request_id;
    this.details = payload.details ?? null;
  }

  /** True for the specific "you are blocked" case the UI must NOT reveal explicitly (REQ-CON-023). */
  get isBlockedSendFailure() {
    return this.code === "ERR-MSG-005";
  }

  get isAuthExpired() {
    return this.code === "ERR-AUTH-001" || this.status === 401;
  }
}
