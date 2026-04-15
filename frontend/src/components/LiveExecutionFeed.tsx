import { Badge } from "@/components/ui/badge";
import { RuntimeModeBadges } from "@/components/RuntimeModeBadges";
import { getApiUrl } from "@/lib/api";
import {
  formatDateTime,
  formatEventType,
  liveEventStatusVariant,
} from "@/lib/job-utils";
import type { JobEvent } from "@/types";

function formatDurationMs(durationMs: number | null | undefined) {
  if (!durationMs || durationMs <= 0) return null;
  if (durationMs < 1000) return `${durationMs}ms`;

  const seconds = durationMs / 1000;
  if (seconds < 60) return `${seconds.toFixed(seconds >= 10 ? 0 : 1)}s`;

  const minutes = Math.floor(seconds / 60);
  const remainingSeconds = Math.round(seconds % 60);
  return `${minutes}m ${remainingSeconds}s`;
}

function formatSize(sizeBytes: unknown) {
  if (typeof sizeBytes !== "number" || Number.isNaN(sizeBytes) || sizeBytes <= 0) {
    return null;
  }
  if (sizeBytes < 1024) {
    return `${sizeBytes} B`;
  }
  return `${(sizeBytes / 1024).toFixed(sizeBytes >= 1024 * 1024 ? 1 : 0)} KB`;
}

export function LiveExecutionFeed({
  events,
  emptyMessage = "No live execution events yet.",
  showAccount = false,
}: {
  events: JobEvent[];
  emptyMessage?: string;
  showAccount?: boolean;
}) {
  const orderedEvents = [...events].sort(
    (left, right) =>
      new Date(right.timestamp).getTime() - new Date(left.timestamp).getTime(),
  );

  if (!orderedEvents.length) {
    return <p className="text-sm text-muted-foreground">{emptyMessage}</p>;
  }

  return (
    <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
      {orderedEvents.map((event) => {
        const duration = formatDurationMs(event.duration_ms);
        const artifact =
          event.detail && typeof event.detail === "object" && !Array.isArray(event.detail)
            ? (event.detail["artifact"] as Record<string, unknown> | undefined)
            : undefined;
        const artifactUrl =
          typeof artifact?.url === "string" ? getApiUrl(artifact.url) : null;
        const artifactSize = formatSize(artifact?.size_bytes);
        const isFlaggedEvent =
          event.event_type === "checkpoint_detected" ||
          event.event_type === "logged_out_detected" ||
          event.status === "failed";
        return (
          <div
            key={event.id}
            className={`rounded-lg border px-3 py-2 ${
              isFlaggedEvent ? "border-amber-500/30 bg-amber-500/5" : "bg-muted/20"
            }`}
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge
                    variant={liveEventStatusVariant[event.status] ?? "outline"}
                  >
                    {event.status.replaceAll("_", " ")}
                  </Badge>
                  <span className="text-xs font-medium text-muted-foreground">
                    {formatEventType(event.event_type)}
                  </span>
                  {showAccount && event.account_name && (
                    <span className="text-xs text-muted-foreground">
                      {event.account_name}
                    </span>
                  )}
                </div>
                <RuntimeModeBadges
                  mode={event.mode}
                  mockMode={event.mock_mode ?? false}
                  debugMode={event.debug_mode ?? false}
                  artifactCaptureEnabled={event.artifact_capture_enabled ?? false}
                  className="pt-0.5"
                />
                <p className="text-sm leading-relaxed">{event.message}</p>
                {artifact && (
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <span>
                      Artifact: {String(artifact.label ?? artifact.artifact_type ?? "Debug artifact")}
                    </span>
                    {artifactSize && <span>{artifactSize}</span>}
                    {artifactUrl && (
                      <a
                        href={artifactUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="font-medium text-foreground underline underline-offset-4"
                      >
                        View artifact
                      </a>
                    )}
                  </div>
                )}
              </div>
              <div className="shrink-0 text-right text-xs text-muted-foreground">
                <p>
                  {formatDateTime(event.timestamp, {
                    hour: "2-digit",
                    minute: "2-digit",
                    second: "2-digit",
                  })}
                </p>
                {duration && <p>{duration}</p>}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
