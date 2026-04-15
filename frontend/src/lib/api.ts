import type {
  Account,
  AccountCreate,
  AccountUpdate,
  WarmupJob,
  Notification,
  DashboardSummary,
  JobDetail,
  ScheduleEntry,
  DailyStats,
  PaginatedJobs,
  AuthUser,
  LoginResponse,
  SettingValue,
  RuntimeSettings,
  WorkerStatus,
} from "@/types";

const BASE_URL = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");

export function getApiUrl(path: string): string {
  if (!BASE_URL) {
    return path;
  }
  if (path.startsWith("http://") || path.startsWith("https://")) {
    return path;
  }
  return `${BASE_URL}${path}`;
}

export class ApiError extends Error {
  status: number;
  path: string;
  body: string;

  constructor(path: string, status: number, body: string) {
    super(`API error ${status} for ${path}: ${body}`);
    this.name = "ApiError";
    this.status = status;
    this.path = path;
    this.body = body;
  }
}

function getToken(): string | null {
  return localStorage.getItem("auth_token");
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options?.headers as Record<string, string>) ?? {}),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${BASE_URL}${path}`, { ...options, headers });

  if (res.status === 401) {
    localStorage.removeItem("auth_token");
    localStorage.removeItem("auth_user");
    if (!path.includes("/auth/")) {
      window.location.href = "/login";
    }
    throw new Error("Session expired");
  }
  if (res.status === 403) {
    throw new Error("You don't have permission to perform this action");
  }
  if (!res.ok) {
    const body = await res.text();
    throw new ApiError(path, res.status, body);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// Auth
export const login = (email: string, password: string) =>
  request<LoginResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });

export const refreshToken = () =>
  request<LoginResponse>("/api/auth/refresh", { method: "POST" });

export const getMe = () => request<AuthUser>("/api/auth/me");

export const updateMe = (data: { name?: string; email?: string; current_password?: string; new_password?: string }) =>
  request<AuthUser>("/api/auth/me", { method: "PUT", body: JSON.stringify(data) });

// Users
export const getUsers = () => request<AuthUser[]>("/api/users");

export const createUser = (data: { email: string; password: string; name: string; role: string }) =>
  request<AuthUser>("/api/users", { method: "POST", body: JSON.stringify(data) });

export const updateUser = (id: string, data: { name?: string; email?: string; role?: string; is_active?: boolean; password?: string }) =>
  request<AuthUser>(`/api/users/${id}`, { method: "PUT", body: JSON.stringify(data) });

export const deleteUser = (id: string) =>
  request<void>(`/api/users/${id}`, { method: "DELETE" });

// Accounts
export const getAccounts = () => request<Account[]>("/api/accounts");
export const getAccount = (id: string) => request<Account>(`/api/accounts/${id}`);
export const createAccount = (data: AccountCreate) =>
  request<Account>("/api/accounts", { method: "POST", body: JSON.stringify(data) });
export const updateAccount = (id: string, data: AccountUpdate) =>
  request<Account>(`/api/accounts/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteAccount = (id: string) =>
  request<void>(`/api/accounts/${id}`, { method: "DELETE" });
export const verifyLogin = (id: string) =>
  request<{ status: string; job_id: string }>(`/api/accounts/${id}/verify-login`, { method: "POST" });
export const scheduleAccount = (id: string, immediate = false) =>
  request<{ status: string; message: string }>(
    `/api/accounts/${id}/schedule${immediate ? "?immediate=true" : ""}`,
    { method: "POST" },
  );

// Jobs
export const getJobs = (params?: { status?: string; account_id?: string; page?: number; per_page?: number }) => {
  const q = new URLSearchParams();
  if (params?.status && params.status !== "all") q.set("status", params.status);
  if (params?.account_id && params.account_id !== "all") q.set("account_id", params.account_id);
  if (params?.page) q.set("page", String(params.page));
  if (params?.per_page) q.set("per_page", String(params.per_page));
  const qs = q.toString();
  return request<PaginatedJobs>(`/api/jobs${qs ? `?${qs}` : ""}`);
};
export const getAccountJobs = (accountId: string) =>
  request<WarmupJob[]>(`/api/accounts/${accountId}/jobs`);
export const getUpcomingJobs = (params?: { limit?: number; account_id?: string }) => {
  const q = new URLSearchParams();
  if (params?.limit) q.set("limit", String(params.limit));
  if (params?.account_id) q.set("account_id", params.account_id);
  const qs = q.toString();
  return request<WarmupJob[]>(`/api/jobs/upcoming${qs ? `?${qs}` : ""}`);
};
export const getJobDetail = (jobId: string) =>
  request<JobDetail>(`/api/jobs/${jobId}`);

// Notifications
export const getNotifications = () => request<Notification[]>("/api/notifications");
export const getUnreadCount = () => request<{ count: number }>("/api/notifications/unread-count");
export const markNotificationRead = (id: string) =>
  request<Notification>(`/api/notifications/${id}/read`, { method: "PUT" });
export const markAllNotificationsRead = () =>
  request<void>("/api/notifications/read-all", { method: "PUT" });

// Dashboard
export const getDashboardSummary = () => request<DashboardSummary>("/api/dashboard/summary");
export const getTodaySchedule = () => request<ScheduleEntry[]>("/api/dashboard/today-schedule");

// Account Stats
export const getAccountStats = (accountId: string) =>
  request<DailyStats[]>(`/api/accounts/${accountId}/stats`);

// Worker Status
export const getWorkerStatus = () =>
  request<WorkerStatus>("/api/worker/status");

// Settings
export const getSettings = () => request<Record<string, SettingValue>>("/api/settings");
export const updateSetting = (key: string, value: string) =>
  request<{ status: string }>(`/api/settings/${key}`, { method: "PUT", body: JSON.stringify({ value }) });
export const sendTestEmail = () =>
  request<{ status: string; message: string }>("/api/settings/test-email", { method: "POST" });
export const getRuntimeSettings = () =>
  request<RuntimeSettings>("/api/settings/runtime");
export const rotateWorkerToken = () =>
  request<{ status: string; worker_secret_token: string; worker_ws_url: string }>(
    "/api/settings/worker-token/rotate",
    { method: "POST" },
  );

// Health
export const healthCheck = () => request<{ status: string }>("/api/health");
