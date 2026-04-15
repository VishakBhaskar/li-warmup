from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.account import Account
from app.models.action_log import ActionLog
from app.models.job import WarmupJob
from app.services.debug_artifacts import list_job_artifacts


class JobAccountSummary(BaseModel):
    id: UUID
    name: str
    email: str
    status: str
    timezone: str
    persona_type: str
    warmup_week: int
    daily_like_target_min: int
    daily_like_target_max: int


class JobLifecycleResponse(BaseModel):
    scheduled_at: datetime
    dispatched_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class JobEventResponse(BaseModel):
    id: UUID
    action_type: str
    event_type: str
    status: str
    message: str
    timestamp: datetime
    duration_ms: int | None = None
    job_id: UUID | None = None
    account_id: UUID | None = None
    session_id: str | None = None
    mode: str | None = None
    mock_mode: bool | None = None
    debug_mode: bool | None = None
    artifact_capture_enabled: bool | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class JobArtifactResponse(BaseModel):
    id: str
    artifact_type: str
    label: str
    reason: str
    timestamp: str
    content_type: str
    size_bytes: int
    url: str
    path: str
    action_type: str = "session"
    session_id: str | None = None


class JobDebugSummaryResponse(BaseModel):
    session_id: str | None = None
    mode: str = "normal"
    mock_mode: bool = False
    debug_mode: bool = False
    artifact_capture_enabled: bool = False
    started_at: datetime | None = None
    ended_at: datetime | None = None
    outcome: str
    counts: dict[str, int] = Field(default_factory=dict)
    last_event: JobEventResponse | None = None
    checkpoint_detected: bool = False
    logged_out_detected: bool = False
    artifact_count: int = 0


class JobResponse(BaseModel):
    id: UUID
    account_id: UUID
    status: str
    scheduled_at: datetime
    dispatched_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    planned_actions: dict[str, Any] | list[Any] | None = None
    executed_actions: dict[str, Any] | list[Any] | None = None
    error: str | None = None
    created_at: datetime
    account_name: str | None = None
    job_type: str = "warmup_session"
    skip_reason: str | None = None
    daily_like_target_min: int | None = None
    daily_like_target_max: int | None = None
    daily_like_target_selected: int | None = None
    session_like_target: int | None = None
    plan_date_local: str | None = None

    model_config = {"from_attributes": True}


class JobDetailResponse(JobResponse):
    account: JobAccountSummary | None = None
    lifecycle: JobLifecycleResponse
    events: list[JobEventResponse] = Field(default_factory=list)
    debug_summary: JobDebugSummaryResponse
    artifacts: list[JobArtifactResponse] = Field(default_factory=list)


def _planned_actions_dict(planned_actions: Any) -> dict[str, Any]:
    return planned_actions if isinstance(planned_actions, dict) else {}


def _coerce_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def extract_job_type(planned_actions: Any) -> str:
    data = _planned_actions_dict(planned_actions)
    job_type = data.get("job_type")
    if isinstance(job_type, str) and job_type:
        return job_type
    return "warmup_session"


def extract_skip_reason(error: str | None, planned_actions: Any) -> str | None:
    if error:
        return error
    data = _planned_actions_dict(planned_actions)
    for key in ("skip_reason", "reason"):
        value = data.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def build_job_response(
    job: WarmupJob,
    account: Account | None = None,
) -> JobResponse:
    account_obj = account or getattr(job, "account", None)
    planned = _planned_actions_dict(job.planned_actions)
    return JobResponse.model_validate(
        {
            **job.__dict__,
            "account_name": account_obj.name if account_obj else None,
            "job_type": extract_job_type(job.planned_actions),
            "skip_reason": extract_skip_reason(job.error, job.planned_actions),
            "daily_like_target_min": _coerce_int(planned.get("daily_like_target_min")),
            "daily_like_target_max": _coerce_int(planned.get("daily_like_target_max")),
            "daily_like_target_selected": _coerce_int(
                planned.get("daily_like_target_selected")
            ),
            "session_like_target": _coerce_int(planned.get("session_like_target")),
            "plan_date_local": (
                str(planned.get("plan_date_local"))
                if planned.get("plan_date_local") is not None
                else None
            ),
        }
    )


def build_job_event_response(action_log: ActionLog) -> JobEventResponse:
    detail = action_log.detail if isinstance(action_log.detail, dict) else {}
    timestamp = action_log.executed_at
    raw_timestamp = detail.get("timestamp")
    if isinstance(raw_timestamp, str):
        try:
            timestamp = datetime.fromisoformat(raw_timestamp)
        except ValueError:
            pass

    event_type = detail.get("event_type")
    if not isinstance(event_type, str) or not event_type:
        event_type = action_log.action_type

    status = detail.get("status")
    if not isinstance(status, str) or not status:
        status = "info"

    message = detail.get("message")
    if not isinstance(message, str) or not message:
        message = event_type.replace("_", " ").capitalize()

    return JobEventResponse.model_validate(
        {
            "id": action_log.id,
            "action_type": action_log.action_type,
            "event_type": event_type,
            "status": status,
            "message": message,
            "timestamp": timestamp,
            "duration_ms": action_log.duration_ms,
            "job_id": action_log.job_id,
            "account_id": action_log.account_id,
            "session_id": (
                str(detail.get("session_id"))
                if detail.get("session_id") is not None
                else None
            ),
            "mode": str(detail.get("mode")) if detail.get("mode") is not None else None,
            "mock_mode": (
                bool(detail.get("mock_mode"))
                if detail.get("mock_mode") is not None
                else None
            ),
            "debug_mode": (
                bool(detail.get("debug_mode"))
                if detail.get("debug_mode") is not None
                else None
            ),
            "artifact_capture_enabled": (
                bool(detail.get("artifact_capture_enabled"))
                if detail.get("artifact_capture_enabled") is not None
                else None
            ),
            "detail": detail,
        }
    )


def _executed_actions_dict(executed_actions: Any) -> dict[str, Any]:
    return executed_actions if isinstance(executed_actions, dict) else {}


def _extract_counts(executed_actions: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for key, value in _executed_actions_dict(executed_actions).items():
        if key == "session_debug":
            continue
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            counts[key] = value
    return counts


def _last_meaningful_event(events: Sequence[JobEventResponse]) -> JobEventResponse | None:
    for event in reversed(list(events)):
        if event.event_type != "debug_artifact":
            return event
    return events[-1] if events else None


def _extract_session_debug(executed_actions: Any) -> dict[str, Any]:
    session_debug = _executed_actions_dict(executed_actions).get("session_debug")
    return session_debug if isinstance(session_debug, dict) else {}


def build_job_debug_summary(
    job: WarmupJob,
    events: Sequence[JobEventResponse],
    artifacts: Sequence[JobArtifactResponse],
) -> JobDebugSummaryResponse:
    session_debug = _extract_session_debug(job.executed_actions)
    last_event = _last_meaningful_event(events)

    session_id = (
        str(session_debug.get("session_id"))
        if session_debug.get("session_id") is not None
        else None
    ) or next((event.session_id for event in reversed(list(events)) if event.session_id), None)

    mock_mode = bool(session_debug.get("mock_mode")) if "mock_mode" in session_debug else any(
        event.mock_mode is True for event in events
    )
    debug_mode = (
        bool(session_debug.get("debug_mode"))
        if "debug_mode" in session_debug
        else any(event.debug_mode is True for event in events)
    )
    artifact_capture_enabled = (
        bool(session_debug.get("artifact_capture_enabled"))
        if "artifact_capture_enabled" in session_debug
        else any(event.artifact_capture_enabled is True for event in events)
    )
    mode = str(session_debug.get("mode") or "") or next(
        (event.mode for event in reversed(list(events)) if event.mode),
        "mock" if mock_mode else "normal",
    )
    checkpoint_detected = any(
        event.event_type == "checkpoint_detected"
        or bool(event.detail.get("checkpoint_detected"))
        or "checkpoint" in event.message.lower()
        for event in events
    )
    logged_out_detected = any(
        event.event_type == "logged_out_detected"
        or event.detail.get("notification_type") == "logged_out"
        or "logged out" in event.message.lower()
        for event in events
    )

    return JobDebugSummaryResponse.model_validate(
        {
            "session_id": session_id,
            "mode": mode,
            "mock_mode": mock_mode,
            "debug_mode": debug_mode,
            "artifact_capture_enabled": artifact_capture_enabled,
            "started_at": job.started_at,
            "ended_at": job.completed_at,
            "outcome": job.status,
            "counts": _extract_counts(job.executed_actions),
            "last_event": last_event,
            "checkpoint_detected": checkpoint_detected,
            "logged_out_detected": logged_out_detected,
            "artifact_count": len(artifacts),
        }
    )


def build_job_detail_response(
    job: WarmupJob,
    account: Account | None = None,
    action_logs: Sequence[ActionLog] | None = None,
) -> JobDetailResponse:
    summary = build_job_response(job, account)
    account_obj = account or getattr(job, "account", None)
    logs = list(action_logs if action_logs is not None else getattr(job, "action_logs", []))

    account_summary = None
    if account_obj is not None:
        account_summary = JobAccountSummary.model_validate(
            {
                "id": account_obj.id,
                "name": account_obj.name,
                "email": account_obj.email,
                "status": account_obj.status,
                "timezone": account_obj.timezone,
                "persona_type": account_obj.persona_type,
                "warmup_week": account_obj.warmup_week,
                "daily_like_target_min": account_obj.daily_like_target_min,
                "daily_like_target_max": account_obj.daily_like_target_max,
            }
        )
    events = [build_job_event_response(log) for log in logs]
    artifacts = [
        JobArtifactResponse.model_validate(artifact)
        for artifact in list_job_artifacts(job.id, logs)
    ]

    return JobDetailResponse.model_validate(
        {
            **summary.model_dump(mode="python"),
            "account": account_summary,
            "lifecycle": JobLifecycleResponse.model_validate(
                {
                    "scheduled_at": job.scheduled_at,
                    "dispatched_at": job.dispatched_at,
                    "started_at": job.started_at,
                    "completed_at": job.completed_at,
                    "created_at": job.created_at,
                }
            ),
            "events": events,
            "debug_summary": build_job_debug_summary(job, events, artifacts),
            "artifacts": artifacts,
        }
    )


__all__ = [
    "JobAccountSummary",
    "JobDetailResponse",
    "JobDebugSummaryResponse",
    "JobEventResponse",
    "JobLifecycleResponse",
    "JobResponse",
    "JobArtifactResponse",
    "build_job_detail_response",
    "build_job_debug_summary",
    "build_job_event_response",
    "build_job_response",
    "extract_job_type",
    "extract_skip_reason",
]
