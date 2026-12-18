import { clearSession, getToken } from "./session";

export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8080/api").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}

type ValidationItem = { loc?: unknown[]; msg?: string };

/** Turns FastAPI's `detail` (a string, or a list of validation errors) into one readable line. */
export function errorMessage(body: unknown, fallback: string): string {
  if (!body || typeof body !== "object") return fallback;
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((item: ValidationItem) => {
        const field = Array.isArray(item.loc) ? item.loc.filter((part) => part !== "body").join(".") : "";
        const message = (item.msg || "").replace(/^Value error, /, "");
        return field ? `${field}: ${message}` : message;
      })
      .filter(Boolean)
      .join("; ") || fallback;
  }
  return fallback;
}

type Options = Omit<RequestInit, "body"> & {
  body?: unknown;
  /** Send the stored token. On a 401 the session is cleared and the browser goes to /login. */
  auth?: boolean;
  timeoutMs?: number;
};

export async function api<T>(path: string, { body, auth = true, timeoutMs = 30_000, headers, ...init }: Options = {}): Promise<T> {
  const requestHeaders = new Headers(headers);
  if (auth) {
    const token = getToken();
    if (token) requestHeaders.set("Authorization", `Bearer ${token}`);
  }
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    requestHeaders.set("Content-Type", "application/json");
    payload = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers: requestHeaders, body: payload, signal: AbortSignal.timeout(timeoutMs) });
  } catch (error) {
    const timedOut = error instanceof DOMException && error.name === "TimeoutError";
    throw new ApiError(timedOut ? "Máy chủ phản hồi quá lâu. Vui lòng thử lại." : "Không kết nối được máy chủ. Kiểm tra mạng hoặc backend.", 0);
  }

  if (response.status === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && auth) {
      clearSession();
      if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
        // A full reload drops any in-memory state that belonged to the expired session.
        // eslint-disable-next-line @next/next/no-location-assign-relative-destination
        window.location.assign("/login?expired=1");
      }
    }
    throw new ApiError(errorMessage(data, `Yêu cầu thất bại (${response.status}).`), response.status);
  }
  return data as T;
}

export function describeError(error: unknown, fallback = "Đã có lỗi xảy ra."): string {
  return error instanceof Error && error.message ? error.message : fallback;
}
