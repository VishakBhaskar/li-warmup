import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Users,
  Activity,
  CheckCircle2,
  Wifi,
  WifiOff,
  Clock,
  X,
  Eye,
} from "lucide-react";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { JobInspectorDialog } from "@/components/JobInspectorDialog";
import { JobStatusBadge } from "@/components/JobStatusBadge";
import { LiveExecutionFeed } from "@/components/LiveExecutionFeed";
import { RuntimeModeBadges } from "@/components/RuntimeModeBadges";
import {
  getDashboardSummary,
  getTodaySchedule,
  getNotifications,
  markNotificationRead,
} from "@/lib/api";
import { useWorkerStatus } from "@/hooks/useWorkerStatus";
import { useWebSocket } from "@/hooks/useWebSocket";
import {
  formatJobType,
  formatTimeOnly,
  getLatestEventByJob,
} from "@/lib/job-utils";
import type { DashboardSummary, Notification, ScheduleEntry } from "@/types";

export default function DashboardPage() {
  const queryClient = useQueryClient();
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const workerStatus = useWorkerStatus();
  const { jobEvents } = useWebSocket();

  const { data: summary, isLoading: summaryLoading } =
    useQuery<DashboardSummary>({
      queryKey: ["dashboard-summary"],
      queryFn: getDashboardSummary,
    });

  const { data: schedule, isLoading: scheduleLoading } = useQuery<
    ScheduleEntry[]
  >({
    queryKey: ["today-schedule"],
    queryFn: getTodaySchedule,
  });

  const { data: notifications } = useQuery<Notification[]>({
    queryKey: ["notifications"],
    queryFn: getNotifications,
  });

  const dismissMutation = useMutation({
    mutationFn: markNotificationRead,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["notifications"] }),
  });

  const unreadAlerts = (notifications ?? [])
    .filter((n) => !n.read)
    .slice(0, 5);

  const latestProgress = getLatestEventByJob(jobEvents);
  const recentLiveEvents = jobEvents.slice(-20);

  const statsCards = [
    { title: "Total Accounts", value: summary?.total_accounts ?? 0, icon: Users },
    { title: "Active Today", value: summary?.active_today ?? 0, icon: Activity },
    { title: "Jobs Completed", value: summary?.jobs_completed_today ?? 0, icon: CheckCircle2 },
  ];

  return (
    <div className="p-6 space-y-6">
      <h1 className="text-2xl font-bold">Dashboard</h1>

      {/* Stats Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {statsCards.map((stat) => (
          <Card key={stat.title}>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground">
                {stat.title}
              </CardTitle>
              <stat.icon className="size-4 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              {summaryLoading ? (
                <Skeleton className="h-8 w-16" />
              ) : (
                <div className="text-2xl font-bold">{stat.value}</div>
              )}
            </CardContent>
          </Card>
        ))}
        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">
              Worker Status
            </CardTitle>
            {workerStatus.online ? (
              <Wifi className="size-4 text-green-500" />
            ) : (
              <WifiOff className="size-4 text-muted-foreground" />
            )}
          </CardHeader>
          <CardContent>
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={workerStatus.online ? "default" : "destructive"}>
                {workerStatus.online ? "Online" : "Offline"}
              </Badge>
              {workerStatus.is_busy && workerStatus.online && (
                <Badge variant="outline">Busy</Badge>
              )}
            </div>
            <RuntimeModeBadges workerStatus={workerStatus} className="mt-2" />
            {workerStatus.online && workerStatus.is_busy && (
              <p className="mt-2 text-xs text-muted-foreground">
                Current job: {workerStatus.current_job_id ?? "dispatching..."}
              </p>
            )}
            {!workerStatus.online && (
              <p className="mt-2 text-xs text-muted-foreground">
                The live worker connection is offline.
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.4fr_0.9fr]">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Clock className="size-4" />
              Today's Schedule
            </CardTitle>
            <CardDescription>
              Pending, dispatched, running, completed, failed, and skipped jobs
              for today with quick access to the plan inspector.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {scheduleLoading ? (
              <div className="space-y-3">
                {[1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-12 w-full" />
                ))}
              </div>
            ) : !schedule?.length ? (
              <p className="text-sm text-muted-foreground">
                No jobs scheduled for today.
              </p>
            ) : (
              <div className="space-y-3">
                {schedule.map((entry) => {
                  const latestEvent = latestProgress.get(entry.id);
                  return (
                    <div
                      key={entry.id}
                      className="rounded-lg border px-3 py-3"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-medium">
                              {entry.account_name ?? "Unknown"}
                            </span>
                            <span className="text-xs text-muted-foreground">
                              {formatTimeOnly(entry.scheduled_at)}
                            </span>
                            <span className="text-xs text-muted-foreground">
                              {formatJobType(entry.job_type)}
                            </span>
                            {entry.daily_like_target_selected !== null &&
                              entry.daily_like_target_selected !== undefined && (
                                <Badge variant="outline">
                                  Like target {entry.daily_like_target_selected}
                                </Badge>
                              )}
                            {entry.skip_reason && (
                              <Badge variant="secondary">Skipped</Badge>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-2">
                            <JobStatusBadge status={entry.status} />
                            {latestEvent && (
                              <p className="text-xs text-muted-foreground">
                                {latestEvent.message}
                              </p>
                            )}
                          </div>
                          {entry.skip_reason && (
                            <p className="text-xs text-muted-foreground">
                              {entry.skip_reason}
                            </p>
                          )}
                        </div>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setSelectedJobId(entry.id)}
                        >
                          <Eye className="size-3.5" />
                          Inspect
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Recent Alerts</CardTitle>
            <CardDescription>
              Unread operator-facing notifications from the worker and safety
              controls.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!unreadAlerts.length ? (
              <p className="text-sm text-muted-foreground">
                No unread notifications.
              </p>
            ) : (
              <div className="space-y-2">
                {unreadAlerts.map((n) => (
                  <div
                    key={n.id}
                    className="flex items-start justify-between gap-2 rounded-md border px-3 py-2"
                  >
                    <div className="min-w-0">
                      <p className="text-sm">{n.message}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">
                        {new Date(n.created_at).toLocaleString()}
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      onClick={() => dismissMutation.mutate(n.id)}
                    >
                      <X className="size-3" />
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Live Execution Feed</CardTitle>
          <CardDescription>
            Structured session events from the worker, including feed load,
            scroll blocks, likes, profile views, checkpoint/logged-out signals,
            and session completion.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <RuntimeModeBadges workerStatus={workerStatus} className="mb-3" />
          <LiveExecutionFeed
            events={recentLiveEvents}
            showAccount
            emptyMessage="No live execution activity yet."
          />
        </CardContent>
      </Card>

      <JobInspectorDialog
        jobId={selectedJobId}
        open={!!selectedJobId}
        onOpenChange={(open) => {
          if (!open) {
            setSelectedJobId(null);
          }
        }}
      />
    </div>
  );
}
