import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  useCallback,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useAuth } from "@/contexts/AuthContext";
import type {
  JobEvent,
  WorkerStatus,
  WsMessage,
  WsJobProgress,
  WsJobUpdate,
  WsNotification,
} from "@/types";

interface WebSocketContextValue {
  isConnected: boolean;
  workerStatus: WorkerStatus;
  lastMessage: WsMessage | null;
  jobEvents: JobEvent[];
}

function createEventId(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function normalizeLifecycleStatus(status: string | undefined) {
  switch (status) {
    case "running":
      return "started";
    case "completed":
      return "completed";
    case "failed":
      return "failed";
    case "skipped":
      return "skipped";
    case "dispatched":
      return "started";
    default:
      return "info";
  }
}

function formatLifecycleMessage(message: string | undefined, status: string) {
  if (message) return message;
  return status
    .replaceAll("_", " ")
    .replace(/\b\w/g, (match) => match.toUpperCase());
}

function buildJobUpdateEvent(msg: WsJobUpdate): JobEvent {
  return {
    id: createEventId("job-update"),
    job_id: msg.job_id,
    account_id: msg.account_id,
    account_name: msg.account_name,
    action_type: msg.job_type ?? "session",
    event_type: msg.event_type ?? `job_${msg.status}`,
    status: normalizeLifecycleStatus(msg.status),
    message: formatLifecycleMessage(msg.message, msg.status),
    timestamp: msg.timestamp ?? new Date().toISOString(),
    duration_ms: null,
    session_id: msg.session_id ?? null,
    mode: msg.mode ?? null,
    mock_mode: msg.mock_mode ?? null,
    debug_mode: msg.debug_mode ?? null,
    artifact_capture_enabled: msg.artifact_capture_enabled ?? null,
    detail: {
      status: msg.status,
      job_type: msg.job_type,
      error: msg.error,
      environment_label: msg.environment_label,
    },
  };
}

function buildJobProgressEvent(msg: WsJobProgress): JobEvent {
  return {
    id: createEventId("job-progress"),
    job_id: msg.job_id,
    account_id: msg.account_id,
    account_name: msg.account_name,
    action_type: msg.action_type ?? msg.action ?? "unknown",
    event_type: msg.event_type ?? msg.action ?? "event",
    status: msg.status ?? "info",
    message:
      msg.message ??
      (msg.event_type ?? msg.action ?? "event")
        .replaceAll("_", " ")
        .replace(/\b\w/g, (match) => match.toUpperCase()),
    timestamp: msg.timestamp ?? new Date().toISOString(),
    duration_ms: msg.duration_ms ?? null,
    session_id: msg.session_id ?? null,
    mode: msg.mode ?? null,
    mock_mode: msg.mock_mode ?? null,
    debug_mode: msg.debug_mode ?? null,
    artifact_capture_enabled: msg.artifact_capture_enabled ?? null,
    detail: msg.detail ?? {},
  };
}

function buildNotificationEvent(msg: WsNotification): JobEvent {
  const eventType =
    msg.notification_type === "logged_out"
      ? "logged_out_detection"
      : msg.notification_type;

  return {
    id: createEventId("notification"),
    account_id: msg.account_id ?? undefined,
    account_name: msg.account_name,
    action_type: "system",
    event_type: eventType,
    status:
      msg.notification_type === "job_failed" ||
      msg.notification_type === "worker_offline" ||
      msg.notification_type === "logged_out"
        ? "failed"
        : "info",
    message: msg.message,
    timestamp: msg.timestamp ?? new Date().toISOString(),
    duration_ms: null,
    detail: {
      notification_type: msg.notification_type,
    },
  };
}

const defaultWorkerStatus: WorkerStatus = {
  online: false,
  is_busy: false,
  current_job_id: null,
};

const WebSocketContext = createContext<WebSocketContextValue>({
  isConnected: false,
  workerStatus: defaultWorkerStatus,
  lastMessage: null,
  jobEvents: [],
});

export function useWebSocket() {
  return useContext(WebSocketContext);
}

const LOCAL_CLOSE_REASONS = new Set([
  "Auth unavailable",
  "Provider cleanup",
  "Stale connection",
]);

function getWsUrl(token: string): string {
  const apiUrl = (import.meta.env.VITE_API_URL ?? "").trim().replace(/\/$/, "");
  const tokenParam = `?token=${encodeURIComponent(token)}`;
  if (apiUrl) {
    return apiUrl.replace(/^http/, "ws") + "/ws/dashboard" + tokenParam;
  }

  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  if (import.meta.env.DEV) {
    return `${protocol}://${window.location.hostname}:8000/ws/dashboard${tokenParam}`;
  }

  return `${protocol}://${window.location.host}/ws/dashboard${tokenParam}`;
}

export function WebSocketProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const { isAuthenticated, isLoading, token } = useAuth();
  const [isConnected, setIsConnected] = useState(false);
  const [workerStatus, setWorkerStatus] =
    useState<WorkerStatus>(defaultWorkerStatus);
  const [lastMessage, setLastMessage] = useState<WsMessage | null>(null);
  const [jobEvents, setJobEvents] = useState<JobEvent[]>([]);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reconnectDelayRef = useRef(1000);
  const connectRef = useRef<() => void>(() => {});
  const mountedRef = useRef(true);
  const shouldReconnectRef = useRef(false);

  const handleMessage = useCallback(
    (msg: WsMessage) => {
      setLastMessage(msg);

      switch (msg.type) {
        case "worker_status":
          setWorkerStatus({
            online: msg.online,
            is_busy: msg.is_busy,
            current_job_id: msg.current_job_id ?? null,
            mode: msg.mode ?? null,
            mock_mode: msg.mock_mode ?? false,
            debug_mode: msg.debug_mode ?? false,
            artifact_capture_enabled: msg.artifact_capture_enabled ?? false,
            environment_label: msg.environment_label ?? null,
          });
          break;

        case "job_update": {
          queryClient.invalidateQueries({ queryKey: ["today-schedule"] });
          queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
          queryClient.invalidateQueries({ queryKey: ["jobs"] });
          queryClient.invalidateQueries({ queryKey: ["upcoming-jobs"] });
          queryClient.invalidateQueries({ queryKey: ["job", msg.job_id] });
          queryClient.invalidateQueries({ queryKey: ["account", msg.account_id] });
          if (msg.account_id) {
            queryClient.invalidateQueries({
              queryKey: ["account-jobs", msg.account_id],
            });
          }
          setJobEvents((prev) => [...prev.slice(-199), buildJobUpdateEvent(msg as WsJobUpdate)]);
          break;
        }

        case "job_progress": {
          setJobEvents((prev) => [
            ...prev.slice(-199),
            buildJobProgressEvent(msg as WsJobProgress),
          ]);
          break;
        }

        case "notification": {
          queryClient.invalidateQueries({ queryKey: ["notifications"] });
          queryClient.invalidateQueries({ queryKey: ["unread-count"] });
          const notifType = msg.notification_type;
          const message = msg.message;

          if (notifType === "logged_out") {
            const accountName = msg.account_name ?? "Unknown";
            toast.error(`Account logged out: ${accountName}`, {
              description: message,
              duration: Infinity,
            });
            // Refresh account data
            if (msg.account_id) {
              queryClient.invalidateQueries({
                queryKey: ["account", msg.account_id],
              });
              queryClient.invalidateQueries({ queryKey: ["accounts"] });
              queryClient.invalidateQueries({
                queryKey: ["account-jobs", msg.account_id],
              });
            }
          } else if (notifType === "worker_offline") {
            toast.error("Worker Offline", {
              description: message,
              duration: 10000,
            });
          } else if (notifType === "job_failed") {
            toast.error("Job Failed", {
              description: message,
              duration: 8000,
            });
          } else {
            toast.info(message);
          }
          setJobEvents((prev) => [
            ...prev.slice(-199),
            buildNotificationEvent(msg as WsNotification),
          ]);
          break;
        }

        case "ping":
        case "pong":
          break;
      }
    },
    [queryClient]
  );

  const clearReconnectTimeout = useCallback(() => {
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = null;
    }
  }, []);

  const closeSocket = useCallback((reason: string) => {
    const ws = wsRef.current;
    wsRef.current = null;
    if (!ws) return;

    ws.onmessage = null;
    ws.onerror = null;
    ws.onclose = null;

    if (ws.readyState === WebSocket.OPEN) {
      ws.close(1000, reason);
      return;
    }

    if (ws.readyState === WebSocket.CONNECTING) {
      ws.onopen = () => {
        ws.close(1000, reason);
      };
    }
  }, []);

  const connect = useCallback(() => {
    if (!mountedRef.current || !shouldReconnectRef.current || !token) return;

    clearReconnectTimeout();
    const url = getWsUrl(token);
    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => {
      if (!mountedRef.current || !shouldReconnectRef.current || wsRef.current !== ws) {
        ws.close(1000, "Stale connection");
        return;
      }
      setIsConnected(true);
      reconnectDelayRef.current = 1000;
    };

    ws.onmessage = (event) => {
      if (!mountedRef.current) return;
      try {
        const data = JSON.parse(event.data) as WsMessage;
        handleMessage(data);
      } catch {
        // ignore
      }
    };

    ws.onclose = (event) => {
      if (wsRef.current === ws) {
        wsRef.current = null;
      }
      if (!mountedRef.current) return;
      setIsConnected(false);
      setWorkerStatus(defaultWorkerStatus);

      if (!shouldReconnectRef.current) return;
      if (event.code === 4001) return;
      if (LOCAL_CLOSE_REASONS.has(event.reason)) return;

      const delay = reconnectDelayRef.current;
      reconnectDelayRef.current = Math.min(delay * 2, 30000);
      reconnectTimeoutRef.current = setTimeout(() => {
        connectRef.current();
      }, delay);
    };

    ws.onerror = () => {
      if (!mountedRef.current) return;
      setIsConnected(false);
    };
  }, [clearReconnectTimeout, handleMessage, token]);

  useEffect(() => {
    connectRef.current = connect;
  }, [connect]);

  useEffect(() => {
    mountedRef.current = true;
    shouldReconnectRef.current = !isLoading && isAuthenticated && !!token;

    if (shouldReconnectRef.current) {
      connect();
    } else {
      clearReconnectTimeout();
      closeSocket("Auth unavailable");
    }

    return () => {
      mountedRef.current = false;
      shouldReconnectRef.current = false;
      clearReconnectTimeout();
      closeSocket("Provider cleanup");
    };
  }, [clearReconnectTimeout, closeSocket, connect, isAuthenticated, isLoading, token]);

  useEffect(() => {
    const interval = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send("ping");
      }
    }, 25000);
    return () => clearInterval(interval);
  }, []);

  return (
    <WebSocketContext.Provider
      value={{ isConnected, workerStatus, lastMessage, jobEvents }}
    >
      {children}
    </WebSocketContext.Provider>
  );
}
