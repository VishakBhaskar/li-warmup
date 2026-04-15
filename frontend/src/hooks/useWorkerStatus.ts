import { useQuery } from "@tanstack/react-query";
import { useWebSocket } from "@/hooks/useWebSocket";
import { getWorkerStatus } from "@/lib/api";
import type { WorkerStatus } from "@/types";

/**
 * Combines the initial REST fetch with real-time WS updates.
 * The WS updates take precedence once the connection is established.
 */
export function useWorkerStatus(): WorkerStatus {
  const { workerStatus: wsStatus, isConnected } = useWebSocket();

  const { data: restStatus } = useQuery({
    queryKey: ["worker-status"],
    queryFn: getWorkerStatus,
    refetchInterval: 60_000, // fallback polling every 60s
  });

  // Prefer WS data if connected, otherwise fall back to REST
  if (isConnected) {
    return wsStatus;
  }

  return restStatus ?? { online: false, is_busy: false, current_job_id: null };
}
