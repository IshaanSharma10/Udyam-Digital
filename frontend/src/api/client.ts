import { getStaffAuthHeader } from "./staffAuth";

const BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  const authHeader = path.startsWith("/api/staff") ? getStaffAuthHeader() : null;
  const finalInit: RequestInit = {
    ...init,
    headers: {
      ...(init?.headers ?? {}),
      // When VITE_API_BASE points at a free ngrok tunnel, ngrok otherwise serves an HTML
      // "are you sure you want to visit this site" interstitial to any request that looks like
      // it came from a real browser (even a fetch() call), instead of proxying it through to the
      // backend - this header is ngrok's own documented way for an API client to skip that.
      // Harmless no-op against a real hosted backend that isn't behind ngrok.
      "ngrok-skip-browser-warning": "true",
      ...(authHeader ? { Authorization: authHeader } : {}),
    },
  };
  try {
    res = await fetch(`${BASE}${path}`, finalInit);
  } catch {
    throw new ApiError(0, "Could not reach the server. Is the backend running?");
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export function get<T>(path: string): Promise<T> {
  return request<T>(path);
}

export function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
}

export function postForm<T>(path: string, form: FormData): Promise<T> {
  return request<T>(path, { method: "POST", body: form });
}
