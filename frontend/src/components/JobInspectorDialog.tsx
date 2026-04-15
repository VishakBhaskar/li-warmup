import { useQuery } from "@tanstack/react-query";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  formatDateTime,
  formatDuration,
  formatJobType,
  getPlannedActionsObject,
  summarizeExecutedActions,
} from "@/lib/job-utils";
import { ApiError, getApiUrl, getJobDetail } from "@/lib/api";
import type { JobDetail } from "@/types";
import { JobStatusBadge } from "@/components/JobStatusBadge";
import { LiveExecutionFeed } from "@/components/LiveExecutionFeed";
import { RuntimeModeBadges } from "@/components/RuntimeModeBadges";

function asRecord(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

function formatScalar(value: unknown) {
  if (value === null || value === undefined) return "\u2014";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function renderCountMap(values: Record<string, unknown> | null) {
  if (!values || !Object.keys(values).length) {
    return <p className="text-sm text-muted-foreground">No totals available.</p>;
  }

  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {Object.entries(values).map(([key, value]) => (
        <div key={key} className="rounded-lg border bg-muted/20 px-3 py-2">
          <p className="text-xs text-muted-foreground">
            {key.replaceAll("_", " ")}
          </p>
          <p className="text-sm font-medium">{formatScalar(value)}</p>
        </div>
      ))}
    </div>
  );
}

function JobInspectorContent({ job }: { job: JobDetail }) {
  const planned = getPlannedActionsObject(job);
  const blocks = Array.isArray(planned?.blocks) ? planned.blocks : [];
  const maxTotals = asRecord(planned?.max_totals);
  const constraints = asRecord(planned?.constraints);
  const executed = asRecord(job.executed_actions);
  const debugSummary = job.debug_summary;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-sm font-medium">
            {job.account?.name ?? job.account_name ?? "Unknown account"}
          </p>
          <p className="text-xs text-muted-foreground">
            {formatJobType(job.job_type)} scheduled {formatDateTime(job.scheduled_at)}
          </p>
        </div>
        <JobStatusBadge status={job.status} />
      </div>

      <RuntimeModeBadges
        mode={debugSummary.mode}
        mockMode={debugSummary.mock_mode}
        debugMode={debugSummary.debug_mode}
        artifactCaptureEnabled={debugSummary.artifact_capture_enabled}
        className="pt-0.5"
      />

      {(job.skip_reason || job.error) && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 px-3 py-2">
          <p className="text-xs font-medium uppercase tracking-wide text-amber-700">
            Skip / Failure Reason
          </p>
          <p className="mt-1 text-sm">{job.skip_reason ?? job.error}</p>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card size="sm">
          <CardHeader>
            <CardTitle>Session Debug Summary</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="rounded-lg border bg-muted/20 px-3 py-2">
                <p className="text-xs text-muted-foreground">Outcome</p>
                <p className="text-sm font-medium">
                  {debugSummary.outcome.replaceAll("_", " ")}
                </p>
              </div>
              <div className="rounded-lg border bg-muted/20 px-3 py-2">
                <p className="text-xs text-muted-foreground">Session ID</p>
                <p className="truncate text-sm font-medium">
                  {debugSummary.session_id ?? "\u2014"}
                </p>
              </div>
              <div className="rounded-lg border bg-muted/20 px-3 py-2">
                <p className="text-xs text-muted-foreground">Started</p>
                <p className="text-sm font-medium">
                  {formatDateTime(debugSummary.started_at)}
                </p>
              </div>
              <div className="rounded-lg border bg-muted/20 px-3 py-2">
                <p className="text-xs text-muted-foreground">Ended</p>
                <p className="text-sm font-medium">
                  {formatDateTime(debugSummary.ended_at)}
                </p>
              </div>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="rounded-lg border bg-muted/20 px-3 py-2">
                <p className="text-xs text-muted-foreground">Duration</p>
                <p className="text-sm font-medium">
                  {formatDuration(debugSummary.started_at, debugSummary.ended_at)}
                </p>
              </div>
              <div className="rounded-lg border bg-muted/20 px-3 py-2">
                <p className="text-xs text-muted-foreground">Artifacts</p>
                <p className="text-sm font-medium">{debugSummary.artifact_count}</p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              {debugSummary.checkpoint_detected && (
                <Badge variant="outline">
                  Checkpoint detected
                </Badge>
              )}
              {debugSummary.logged_out_detected && (
                <Badge variant="outline">
                  Logged out detected
                </Badge>
              )}
            </div>
            <div>
              <p className="mb-1 text-xs font-medium text-muted-foreground">
                Last event
              </p>
              {debugSummary.last_event ? (
                <div className="rounded-lg border bg-muted/20 px-3 py-2">
                  <p className="text-sm font-medium">
                    {debugSummary.last_event.message}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {formatDateTime(debugSummary.last_event.timestamp)}
                  </p>
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">
                  No session events have been recorded yet.
                </p>
              )}
            </div>
            <div>
              <p className="mb-1 text-xs font-medium text-muted-foreground">
                Counts summary
              </p>
              {renderCountMap(debugSummary.counts)}
            </div>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardTitle>Lifecycle</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted-foreground">Scheduled</span>
              <span>{formatDateTime(job.lifecycle.scheduled_at)}</span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted-foreground">Dispatched</span>
              <span>{formatDateTime(job.lifecycle.dispatched_at)}</span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted-foreground">Started</span>
              <span>{formatDateTime(job.lifecycle.started_at)}</span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted-foreground">Completed</span>
              <span>{formatDateTime(job.lifecycle.completed_at)}</span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted-foreground">Created</span>
              <span>{formatDateTime(job.lifecycle.created_at)}</span>
            </div>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardTitle>Planner Summary</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-2 sm:grid-cols-2">
            <div className="rounded-lg border bg-muted/20 px-3 py-2">
              <p className="text-xs text-muted-foreground">Configured like range</p>
              <p className="text-sm font-medium">
                {job.daily_like_target_min ?? 0} - {job.daily_like_target_max ?? 0}
              </p>
            </div>
            <div className="rounded-lg border bg-muted/20 px-3 py-2">
              <p className="text-xs text-muted-foreground">Today's selected target</p>
              <p className="text-sm font-medium">
                {job.daily_like_target_selected ?? 0}
              </p>
            </div>
            <div className="rounded-lg border bg-muted/20 px-3 py-2">
              <p className="text-xs text-muted-foreground">Session like target</p>
              <p className="text-sm font-medium">{job.session_like_target ?? 0}</p>
            </div>
            <div className="rounded-lg border bg-muted/20 px-3 py-2">
              <p className="text-xs text-muted-foreground">Plan date</p>
              <p className="text-sm font-medium">{job.plan_date_local ?? "\u2014"}</p>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card size="sm">
        <CardHeader>
          <CardTitle>Debug Artifacts</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {!job.artifacts.length ? (
            <p className="text-sm text-muted-foreground">
              No debug artifacts were captured for this session.
            </p>
          ) : (
            job.artifacts.map((artifact) => (
              <div
                key={artifact.id}
                className="flex flex-wrap items-start justify-between gap-3 rounded-lg border px-3 py-3"
              >
                <div>
                  <p className="text-sm font-medium">{artifact.label}</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {artifact.artifact_type.replaceAll("_", " ")} at{" "}
                    {formatDateTime(artifact.timestamp)}
                  </p>
                  {artifact.reason && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      {artifact.reason}
                    </p>
                  )}
                </div>
                <div className="flex flex-col items-end gap-2 text-xs text-muted-foreground">
                  <span>{Math.max(1, Math.round(artifact.size_bytes / 1024))} KB</span>
                  <a
                    href={getApiUrl(artifact.url)}
                    target="_blank"
                    rel="noreferrer"
                    className="text-sm font-medium text-foreground underline underline-offset-4"
                  >
                    View
                  </a>
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <Card size="sm">
        <CardHeader>
          <CardTitle>Planned Blocks</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {!blocks.length ? (
            <p className="text-sm text-muted-foreground">
              No planned blocks were recorded for this job.
            </p>
          ) : (
            blocks.map((block, index) => {
              const blockRecord = asRecord(block);
              const actions = Array.isArray(blockRecord?.actions)
                ? blockRecord.actions
                : [];

              return (
                <div key={`${blockRecord?.block_type ?? "block"}-${index}`} className="rounded-lg border px-3 py-3">
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-sm font-medium">
                      {String(blockRecord?.block_type ?? "block").replaceAll("_", " ")}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {actions.length} action {actions.length === 1 ? "entry" : "entries"}
                    </p>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {actions.map((action, actionIndex) => {
                      const actionRecord = asRecord(action);
                      return (
                        <div
                          key={`${actionRecord?.type ?? "action"}-${actionIndex}`}
                          className="rounded-md border bg-muted/20 px-2.5 py-1.5 text-xs"
                        >
                          {String(actionRecord?.type ?? "unknown").replaceAll("_", " ")}:{" "}
                          {formatScalar(actionRecord?.count)}
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card size="sm">
          <CardHeader>
            <CardTitle>Target Totals</CardTitle>
          </CardHeader>
          <CardContent>{renderCountMap(maxTotals)}</CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardTitle>Executed Actions</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm font-medium">
              {summarizeExecutedActions(job.executed_actions)}
            </p>
            {renderCountMap(executed)}
          </CardContent>
        </Card>
      </div>

      <Card size="sm">
        <CardHeader>
          <CardTitle>Constraints</CardTitle>
        </CardHeader>
        <CardContent>{renderCountMap(constraints)}</CardContent>
      </Card>

      <Card size="sm">
        <CardHeader>
          <CardTitle>Execution Timeline</CardTitle>
        </CardHeader>
        <CardContent>
          <LiveExecutionFeed
            events={job.events}
            emptyMessage="No execution events have been recorded for this job."
          />
        </CardContent>
      </Card>

      <details className="rounded-lg border px-3 py-2">
        <summary className="cursor-pointer text-sm font-medium">
          Raw planner / execution JSON
        </summary>
        <div className="mt-3 space-y-3">
          <div>
            <p className="mb-1 text-xs font-medium text-muted-foreground">
              planned_actions
            </p>
            <pre className="overflow-x-auto rounded-md bg-muted/30 p-3 text-xs">
              {JSON.stringify(job.planned_actions, null, 2)}
            </pre>
          </div>
          <div>
            <p className="mb-1 text-xs font-medium text-muted-foreground">
              executed_actions
            </p>
            <pre className="overflow-x-auto rounded-md bg-muted/30 p-3 text-xs">
              {JSON.stringify(job.executed_actions, null, 2)}
            </pre>
          </div>
          <div>
            <p className="mb-1 text-xs font-medium text-muted-foreground">
              debug_summary
            </p>
            <pre className="overflow-x-auto rounded-md bg-muted/30 p-3 text-xs">
              {JSON.stringify(job.debug_summary, null, 2)}
            </pre>
          </div>
          <div>
            <p className="mb-1 text-xs font-medium text-muted-foreground">
              artifacts
            </p>
            <pre className="overflow-x-auto rounded-md bg-muted/30 p-3 text-xs">
              {JSON.stringify(job.artifacts, null, 2)}
            </pre>
          </div>
        </div>
      </details>
    </div>
  );
}

export function JobInspectorDialog({
  jobId,
  open,
  onOpenChange,
}: {
  jobId: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { data, error, isLoading, refetch } = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => getJobDetail(jobId!),
    enabled: open && !!jobId,
    retry: false,
  });

  const errorMessage =
    error instanceof ApiError
      ? `${error.status} while loading ${error.path}`
      : error instanceof Error
        ? error.message
        : null;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle>Job Plan Inspector</DialogTitle>
          <DialogDescription>
            Review planner output, lifecycle state, execution events, and the raw
            JSON behind this job.
          </DialogDescription>
        </DialogHeader>

        {isLoading ? (
          <div className="space-y-3">
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-40 w-full" />
            <Skeleton className="h-48 w-full" />
          </div>
        ) : !jobId ? (
          <p className="text-sm text-muted-foreground">
            Select a job to inspect its plan.
          </p>
        ) : errorMessage ? (
          <div className="space-y-3 rounded-lg border border-destructive/20 bg-destructive/5 p-4">
            <div>
              <p className="text-sm font-medium">Could not load job details.</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {errorMessage}
              </p>
            </div>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  void refetch();
                }}
              >
                Retry
              </Button>
            </div>
          </div>
        ) : data ? (
          <JobInspectorContent job={data} />
        ) : (
          <p className="text-sm text-muted-foreground">
            No planner data is available for this job yet.
          </p>
        )}
      </DialogContent>
    </Dialog>
  );
}
