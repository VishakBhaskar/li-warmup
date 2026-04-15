"""Worker configuration — loaded from environment variables or .env file."""
import os

from dotenv import load_dotenv

load_dotenv()


class WorkerSettings:
    CLOUD_WS_URL: str = os.getenv(
        "CLOUD_WS_URL",
        "ws://localhost:8000/ws/worker?token=dev-secret-token",
    )
    MULTILOGIN_EMAIL: str = os.getenv("MULTILOGIN_EMAIL", "")
    MULTILOGIN_PASSWORD: str = os.getenv("MULTILOGIN_PASSWORD", "")
    HEARTBEAT_INTERVAL: int = int(os.getenv("HEARTBEAT_INTERVAL", "20"))
    MAX_CONCURRENT: int = int(os.getenv("MAX_CONCURRENT", "1"))
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    DISPLAY: str = os.getenv("DISPLAY", ":0")
    MOCK_MODE: bool = os.getenv("MOCK_MODE", "false").lower() in ("true", "1", "yes")
    DEBUG_MODE: bool = os.getenv("DEBUG_MODE", "").lower() in ("true", "1", "yes")
    ENABLE_DEBUG_ARTIFACTS: bool = os.getenv(
        "ENABLE_DEBUG_ARTIFACTS",
        "true" if DEBUG_MODE else "false",
    ).lower() in ("true", "1", "yes")
    DEBUG_ARTIFACT_MAX_PER_SESSION: int = int(
        os.getenv("DEBUG_ARTIFACT_MAX_PER_SESSION", "4")
    )
    DEBUG_ARTIFACT_LABEL: str = os.getenv("DEBUG_ARTIFACT_LABEL", "Local Debug Worker")
    DEBUG_SCREENSHOT_MAX_BYTES: int = int(
        os.getenv("DEBUG_SCREENSHOT_MAX_BYTES", "524288")
    )


settings = WorkerSettings()
