export interface Account {
  id: string;
  name: string;
  email: string;
  multilogin_profile_id: string;
  multilogin_folder_id: string;
  timezone: string;
  active_window_start: number;
  active_window_end: number;
  active_days: string[];
  daily_like_target_min: number;
  daily_like_target_max: number;
  persona_type: string;
  persona_config: Record<string, unknown>;
  warmup_week: number;
  status: string;
  persona_seed: string | null;
  cooldown_until: string | null;
  quarantined_until: string | null;
  last_checkpoint_at: string | null;
  consecutive_failures: number;
  safety_warnings: Array<{ code: string; severity: string; message: string }>;
  created_at: string;
  updated_at: string | null;
}

export interface AccountCreate {
  name: string;
  email: string;
  multilogin_profile_id: string;
  multilogin_folder_id: string;
  timezone?: string;
  active_window_start?: number;
  active_window_end?: number;
  active_days?: string[];
  daily_like_target_min?: number;
  daily_like_target_max?: number;
  persona_type?: string;
}

export interface AccountUpdate {
  name?: string;
  email?: string;
  multilogin_profile_id?: string;
  multilogin_folder_id?: string;
  timezone?: string;
  active_window_start?: number;
  active_window_end?: number;
  active_days?: string[];
  daily_like_target_min?: number;
  daily_like_target_max?: number;
  persona_type?: string;
  warmup_week?: number;
  status?: string;
}

export interface JobAccountSummary {
  id: string;
  name: string;
  email: string;
  status: string;
  timezone: string;
  persona_type: string;
  warmup_week: number;
  daily_like_target_min: number;
  daily_like_target_max: number;
}

export interface JobLifecycle {
  scheduled_at: string;
  dispatched_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface JobEvent {
  id: string;
  action_type: string;
  event_type: string;
  status: string;
  message: string;
  timestamp: string;
  duration_ms: number | null;
  detail: Record<string, unknown>;
  job_id?: string;
  account_id?: string;
  account_name?: string;
  session_id?: string | null;
  mode?: string | null;
  mock_mode?: boolean | null;
  debug_mode?: boolean | null;
  artifact_capture_enabled?: boolean | null;
}

export interface JobArtifact {
  id: string;
  artifact_type: string;
  label: string;
  reason: string;
  timestamp: string;
  content_type: string;
  size_bytes: number;
  url: string;
  path: string;
  action_type: string;
  session_id: string | null;
}

export interface JobDebugSummary {
  session_id: string | null;
  mode: string;
  mock_mode: boolean;
  debug_mode: boolean;
  artifact_capture_enabled: boolean;
  started_at: string | null;
  ended_at: string | null;
  outcome: string;
  counts: Record<string, number>;
  last_event: JobEvent | null;
  checkpoint_detected: boolean;
  logged_out_detected: boolean;
  artifact_count: number;
}

export interface WarmupJob {
  id: string;
  account_id: string;
  status: string;
  scheduled_at: string;
  dispatched_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  planned_actions: Record<string, unknown> | unknown[] | null;
  executed_actions: Record<string, unknown> | unknown[] | null;
  error: string | null;
  created_at: string;
  account_name: string | null;
  job_type: string;
  skip_reason: string | null;
  daily_like_target_min: number | null;
  daily_like_target_max: number | null;
  daily_like_target_selected: number | null;
  session_like_target: number | null;
  plan_date_local: string | null;
}

export interface JobDetail extends WarmupJob {
  account: JobAccountSummary | null;
  lifecycle: JobLifecycle;
  events: JobEvent[];
  debug_summary: JobDebugSummary;
  artifacts: JobArtifact[];
}

export interface Notification {
  id: string;
  account_id: string | null;
  type: string;
  message: string;
  read: boolean;
  created_at: string;
}

export interface DashboardSummary {
  total_accounts: number;
  active_today: number;
  jobs_completed_today: number;
}

export interface ScheduleEntry {
  id: string;
  account_id: string;
  account_name: string | null;
  scheduled_at: string | null;
  status: string;
  job_type?: string;
  skip_reason?: string | null;
  daily_like_target_selected?: number | null;
}

export interface DailyStats {
  date: string;
  likes: number;
  views: number;
  scrolls: number;
}

export interface WorkerStatus {
  online: boolean;
  is_busy: boolean;
  current_job_id: string | null;
  mode?: string | null;
  mock_mode?: boolean;
  debug_mode?: boolean;
  artifact_capture_enabled?: boolean;
  environment_label?: string | null;
  last_heartbeat?: string | null;
}

export interface SettingValue {
  value: string;
}

export interface RuntimeSettings {
  worker_secret_token: string;
  worker_ws_url: string;
  max_concurrent: number;
  session_timeout_minutes: number;
}

export interface PaginatedJobs {
  items: WarmupJob[];
  total: number;
  page: number;
  per_page: number;
  pages: number;
}

// ── WebSocket message types ──────────────────────────────────────

export interface WsWorkerStatus {
  type: "worker_status";
  online: boolean;
  is_busy: boolean;
  current_job_id: string | null;
  mode?: string | null;
  mock_mode?: boolean;
  debug_mode?: boolean;
  artifact_capture_enabled?: boolean;
  environment_label?: string | null;
}

export interface WsJobUpdate {
  type: "job_update";
  job_id: string;
  status: string;
  job_type?: string;
  event_type?: string;
  message?: string;
  timestamp?: string;
  account_name?: string;
  account_id?: string;
  started_at?: string;
  completed_at?: string;
  error?: string;
  session_id?: string | null;
  mode?: string | null;
  mock_mode?: boolean;
  debug_mode?: boolean;
  artifact_capture_enabled?: boolean;
  environment_label?: string | null;
}

export interface WsJobProgress {
  type: "job_progress";
  job_id: string;
  action: string;
  action_type?: string;
  event_type?: string;
  status?: string;
  message?: string;
  timestamp?: string;
  duration_ms?: number | null;
  detail: Record<string, unknown>;
  account_name?: string;
  account_id?: string;
  session_id?: string | null;
  mode?: string | null;
  mock_mode?: boolean;
  debug_mode?: boolean;
  artifact_capture_enabled?: boolean;
  environment_label?: string | null;
}

export interface WsNotification {
  type: "notification";
  id: string;
  notification_type: string;
  message: string;
  account_id: string | null;
  account_name?: string;
  timestamp?: string | null;
}

export interface WsPing {
  type: "ping" | "pong";
}

export type WsMessage =
  | WsWorkerStatus
  | WsJobUpdate
  | WsJobProgress
  | WsNotification
  | WsPing;

// ── Auth types ───────────────────────────────────────────────────

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  role: "admin" | "manager" | "viewer";
  is_active: boolean;
  last_login_at: string | null;
  created_at?: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
}
