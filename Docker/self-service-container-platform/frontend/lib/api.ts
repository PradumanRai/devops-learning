export type Role = "admin" | "developer" | "viewer";
export type User = { id: number; username: string; role: Role; is_active: boolean; created_at: string };
export type Template = { id: number; slug: string; name: string; description: string; category: string; image: string; container_port: number | null; env: Record<string, string>; memory_mb: number; cpus: number };
export type Deployment = { id: number; name: string; owner_id: number; owner_name: string; template_slug: string | null; image: string; status: "deploying" | "running" | "stopped" | "failed"; host_port: number | null; container_port: number | null; url: string | null; env: Record<string, string>; memory_mb: number; cpus: number; error: string | null; created_at: string; updated_at: string; can_manage: boolean };
export type Sample = { t: number; cpu_percent: number; memory_bytes: number; memory_limit: number; net_rx: number; net_tx: number };
export type Stats = { status: string; memory_limit: number; cpu_limit: number; current: Sample | null; history: Sample[] };
export type Event = { id: number; deployment_id: number | null; deployment_name: string; username: string; action: string; status: string; message: string; created_at: string };
export type Overview = { total: number; running: number; stopped: number; failed: number; deploying: number; cpu_percent: number; memory_bytes: number; docker_ok: boolean };

const KEY = "scp_token";
export const getToken = () => (typeof window === "undefined" ? "" : localStorage.getItem(KEY) || "");
export const setToken = (t: string) => localStorage.setItem(KEY, t);
export const clearToken = () => localStorage.removeItem(KEY);

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: opts.method || "GET",
    headers: { "Content-Type": "application/json", ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    const msg = Array.isArray(d) ? d.map((e: any) => e.msg?.replace(/^Value error, /, "")).join("; ") : d || res.statusText;
    throw new ApiError(res.status, msg);
  }
  return data as T;
}

export function wsUrl(path: string) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/api${path}${path.includes("?") ? "&" : "?"}token=${encodeURIComponent(getToken())}`;
}

export const fmtBytes = (n: number) => {
  if (!n) return "0 MB";
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(0)} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(0)} MB`;
  return `${(n / 1024 ** 3).toFixed(2)} GB`;
};
export const timeAgo = (iso: string) => {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
};
export const can = { deploy: (r?: Role) => r === "admin" || r === "developer" };
