import base64
import binascii
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from app.config import settings
from app.models.action_log import ActionLog

_EXTENSION_BY_CONTENT_TYPE = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "text/plain": ".txt",
}


def _artifacts_root() -> Path:
    root = Path(settings.DEBUG_ARTIFACTS_DIR)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _artifact_timestamp(detail: dict[str, Any]) -> str:
    raw_timestamp = detail.get("timestamp")
    if isinstance(raw_timestamp, str) and raw_timestamp:
        return raw_timestamp
    return datetime.now(timezone.utc).isoformat()


def build_artifact_metadata(
    job_id: UUID | str,
    artifact: dict[str, Any],
    detail: dict[str, Any],
) -> dict[str, Any] | None:
    artifact_id = artifact.get("id")
    if not isinstance(artifact_id, str) or not artifact_id:
        return None

    return {
        "id": artifact_id,
        "artifact_type": str(artifact.get("artifact_type") or "file"),
        "label": str(artifact.get("label") or "Debug artifact"),
        "reason": str(artifact.get("reason") or ""),
        "timestamp": _artifact_timestamp(detail),
        "content_type": str(artifact.get("content_type") or "application/octet-stream"),
        "size_bytes": int(artifact.get("size_bytes") or 0),
        "path": str(artifact.get("path") or ""),
        "url": str(artifact.get("url") or f"/api/jobs/{job_id}/artifacts/{artifact_id}"),
        "action_type": str(detail.get("action_type") or "session"),
        "session_id": (
            str(detail.get("session_id"))
            if detail.get("session_id") is not None
            else None
        ),
    }


def list_job_artifacts(
    job_id: UUID | str,
    action_logs: list[ActionLog],
) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    for log in action_logs:
        detail = log.detail if isinstance(log.detail, dict) else {}
        if detail.get("event_type") != "debug_artifact":
            continue
        artifact = detail.get("artifact")
        if not isinstance(artifact, dict):
            continue
        metadata = build_artifact_metadata(job_id, artifact, detail)
        if metadata is not None:
            artifacts.append(metadata)
    artifacts.sort(key=lambda item: item["timestamp"])
    return artifacts


def save_job_artifact(
    job_id: UUID | str,
    detail: dict[str, Any],
    *,
    existing_count: int,
) -> dict[str, Any] | None:
    if existing_count >= max(0, settings.DEBUG_ARTIFACT_MAX_PER_JOB):
        return None

    artifact = detail.get("artifact")
    if not isinstance(artifact, dict):
        return None

    content_base64 = artifact.get("content_base64")
    if not isinstance(content_base64, str) or not content_base64:
        return None

    try:
        content = base64.b64decode(content_base64, validate=True)
    except (binascii.Error, ValueError):
        return None

    if not content:
        return None

    max_bytes = max(1024, settings.DEBUG_ARTIFACT_MAX_BYTES)
    content = content[:max_bytes]

    content_type = str(artifact.get("content_type") or "application/octet-stream")
    extension = _EXTENSION_BY_CONTENT_TYPE.get(content_type, ".bin")
    artifact_id = uuid4().hex
    job_dir = _artifacts_root() / str(job_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    file_path = job_dir / f"{artifact_id}{extension}"
    file_path.write_bytes(content)

    return {
        "id": artifact_id,
        "artifact_type": str(artifact.get("artifact_type") or "file"),
        "label": str(artifact.get("label") or "Debug artifact"),
        "reason": str(artifact.get("reason") or ""),
        "content_type": content_type,
        "size_bytes": len(content),
        "path": str(file_path),
        "url": f"/api/jobs/{job_id}/artifacts/{artifact_id}",
    }


__all__ = [
    "build_artifact_metadata",
    "list_job_artifacts",
    "save_job_artifact",
]
