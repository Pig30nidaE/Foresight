import { AxiosHeaders, isAxiosError } from "axios";

// Query and component state may outlive the request. Detach the transport only
// after the last authentication retry, keeping status, detail and cancellation.
export function rejectApiError(error: unknown): never {
  if (isAxiosError(error)) {
    delete error.config;
    delete error.request;
    delete error.cause;
    if ("event" in error) delete error.event;
    if (error.response) {
      delete error.response.request;
      error.response.config = { headers: new AxiosHeaders() };
    }
  }
  throw error;
}

export function isNetworkFailure(error: unknown): boolean {
  return isAxiosError(error) && (error.code === "ERR_NETWORK" || error.code === "ECONNABORTED" || error.code === "ETIMEDOUT");
}

// Axios has already handled token renewal by the time a read reaches Query.
export function retryApiRead(failures: number, error: unknown): boolean {
  if (failures >= 1) return false;
  if (!isAxiosError(error)) return true;
  const response = error.response;
  if (!response) return isNetworkFailure(error);
  if (response.headers["retry-after"] != null) return false;
  return response.status === 408 || response.status >= 500;
}

/** Retry-After is a delay in seconds or an absolute HTTP date. */
export function retryDeadline(error: unknown, receivedAt: number): number {
  if (!isAxiosError(error)) return 0;
  const response = error.response;
  if (response?.status !== 429 && response?.status !== 503) return 0;
  const value = String(response.headers["retry-after"] ?? "").trim();
  const deadline = /^\d+$/.test(value) ? receivedAt + Number(value) * 1000
    : /^[a-z]{3}/i.test(value) ? Date.parse(value) : NaN;
  if (!Number.isFinite(new Date(deadline).getTime())) return receivedAt + 60_000;
  return deadline > receivedAt ? deadline : 0;
}

/** Normalize FastAPI `detail` (string | validation array | object) for UI. */
export function apiErrorDetail(err: unknown): string {
  const d = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    return d
      .map((item) => {
        if (item && typeof item === "object" && "msg" in item) {
          return String((item as { msg?: string }).msg ?? "");
        }
        return JSON.stringify(item);
      })
      .filter(Boolean)
      .join(", ");
  }
  if (d && typeof d === "object" && "message" in d) {
    return String((d as { message: string }).message);
  }
  if (err instanceof Error) return err.message;
  return "요청 처리 중 오류가 발생했습니다.";
}
