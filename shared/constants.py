"""Shared constants between backend and worker."""

# Account statuses
STATUS_ACTIVE = "active"
STATUS_PAUSED = "paused"
STATUS_LOGGED_OUT = "logged_out"
STATUS_ERROR = "error"

ACCOUNT_STATUSES = [STATUS_ACTIVE, STATUS_PAUSED, STATUS_LOGGED_OUT, STATUS_ERROR]

# Job statuses
JOB_PENDING = "pending"
JOB_DISPATCHED = "dispatched"
JOB_RUNNING = "running"
JOB_COMPLETED = "completed"
JOB_FAILED = "failed"
JOB_SKIPPED = "skipped"

JOB_STATUSES = [JOB_PENDING, JOB_DISPATCHED, JOB_RUNNING, JOB_COMPLETED, JOB_FAILED, JOB_SKIPPED]

# Action types
ACTION_SCROLL = "scroll"
ACTION_LIKE = "like"
ACTION_VIEW_PROFILE = "view_profile"
ACTION_COMMENT = "comment"
ACTION_CONNECT = "connect"
ACTION_IDLE = "idle"

ACTION_TYPES = [ACTION_SCROLL, ACTION_LIKE, ACTION_VIEW_PROFILE, ACTION_COMMENT, ACTION_CONNECT, ACTION_IDLE]

# Notification types
NOTIF_LOGGED_OUT = "logged_out"
NOTIF_JOB_FAILED = "job_failed"
NOTIF_WORKER_OFFLINE = "worker_offline"
NOTIF_WARMUP_COMPLETE = "warmup_complete"

NOTIFICATION_TYPES = [NOTIF_LOGGED_OUT, NOTIF_JOB_FAILED, NOTIF_WORKER_OFFLINE, NOTIF_WARMUP_COMPLETE]

# Days of week
DAYS_OF_WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DEFAULT_ACTIVE_DAYS = ["mon", "tue", "wed", "thu", "fri"]

# Warmup defaults
DEFAULT_WINDOW_START = 9
DEFAULT_WINDOW_END = 17
DEFAULT_TIMEZONE = "UTC"
