import type { Account, JobEvent, WarmupJob } from "@/types";

export const jobStatusVariant: Record<
  string,
  "default" | "secondary" | "destructive" | "outline"
> = {
  completed: "default",
  running: "secondary",
  pending: "outline",
  dispatched: "outline",
  failed: "destructive",
  skipped: "secondary",
};

export const liveEventStatusVariant: Record<
  string,
  "default" | "secondary" | "destructive" | "outline"
> = {
  started: "outline",
  completed: "default",
  success: "default",
  captured: "secondary",
  skipped: "secondary",
  failed: "destructive",
  info: "outline",
};

export function formatDateTime(
  iso: string | null | undefined,
  options?: Intl.DateTimeFormatOptions,
) {
  if (!iso) return "\u2014";
  return new Date(iso).toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    ...options,
  });
}

export function formatTimeOnly(iso: string | null | undefined) {
  if (!iso) return "\u2014";
  return new Date(iso).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDuration(
  start: string | null | undefined,
  end: string | null | undefined,
) {
  if (!start || !end) return "\u2014";
  const ms = new Date(end).getTime() - new Date(start).getTime();
  const seconds = Math.max(0, Math.round(ms / 1000));
  if (seconds < 60) return `${seconds}s`;
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

export function formatJobType(jobType: string | null | undefined) {
  if (!jobType || jobType === "warmup_session") return "Warmup Session";
  return jobType
    .replaceAll("_", " ")
    .replace(/\b\w/g, (match) => match.toUpperCase());
}

export function summarizeExecutedActions(actions: unknown) {
  if (!actions || typeof actions !== "object" || Array.isArray(actions)) {
    return "\u2014";
  }
  const data = actions as Record<string, unknown>;
  const parts: string[] = [];
  if (data.likes) parts.push(`${data.likes} likes`);
  if (data.views) parts.push(`${data.views} views`);
  if (data.scrolls) parts.push(`${data.scrolls} scrolls`);
  if (data.idles) parts.push(`${data.idles} idles`);
  return parts.length ? parts.join(", ") : "\u2014";
}

export function getPlannedActionsObject(job: Pick<WarmupJob, "planned_actions"> | null | undefined) {
  const plannedActions = job?.planned_actions;
  if (!plannedActions || typeof plannedActions !== "object" || Array.isArray(plannedActions)) {
    return null;
  }
  return plannedActions as Record<string, unknown>;
}

export function formatEventType(eventType: string | null | undefined) {
  if (!eventType) return "Event";
  return eventType
    .replaceAll("_", " ")
    .replace(/\b\w/g, (match) => match.toUpperCase());
}

export function getTodaySelectedLikeTarget(
  account: Account | null | undefined,
  jobs: WarmupJob[] | null | undefined,
) {
  if (!account || !jobs?.length) return null;
  const today = new Intl.DateTimeFormat("en-CA", {
    timeZone: account.timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());

  const todaysJob = jobs.find((job) => {
    if (job.plan_date_local) return job.plan_date_local === today;
    return new Intl.DateTimeFormat("en-CA", {
      timeZone: account.timezone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(new Date(job.scheduled_at)) === today;
  });

  return todaysJob?.daily_like_target_selected ?? null;
}

export function getLatestEventByJob(events: JobEvent[]) {
  const latest = new Map<string, JobEvent>();
  for (const event of events) {
    if (!event.job_id) {
      continue;
    }

    const existing = latest.get(event.job_id);
    if (
      !existing ||
      new Date(event.timestamp).getTime() >= new Date(existing.timestamp).getTime()
    ) {
      latest.set(event.job_id, event);
    }
  }
  return latest;
}
