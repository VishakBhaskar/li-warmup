import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  Pause,
  Play,
  Trash2,
  AlertTriangle,
  ShieldCheck,
  Loader2,
  CalendarPlus,
  Eye,
} from "lucide-react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  getAccount,
  getAccountJobs,
  getAccountStats,
  updateAccount,
  deleteAccount,
  verifyLogin,
  scheduleAccount,
} from "@/lib/api";
import { JobInspectorDialog } from "@/components/JobInspectorDialog";
import { JobStatusBadge } from "@/components/JobStatusBadge";
import { LiveExecutionFeed } from "@/components/LiveExecutionFeed";
import { RuntimeModeBadges } from "@/components/RuntimeModeBadges";
import { useWorkerStatus } from "@/hooks/useWorkerStatus";
import { useWebSocket } from "@/hooks/useWebSocket";
import {
  formatJobType,
  getTodaySelectedLikeTarget,
  summarizeExecutedActions,
} from "@/lib/job-utils";
import type { Account, DailyStats, WarmupJob } from "@/types";

const TIMEZONES = [
  "UTC", "America/New_York", "America/Chicago", "America/Denver",
  "America/Los_Angeles", "Europe/London", "Europe/Paris", "Europe/Berlin",
  "Asia/Kolkata", "Asia/Tokyo", "Asia/Shanghai", "Asia/Singapore",
  "Australia/Sydney", "Pacific/Auckland",
];

const DAYS = [
  { value: "mon", label: "Mon" },
  { value: "tue", label: "Tue" },
  { value: "wed", label: "Wed" },
  { value: "thu", label: "Thu" },
  { value: "fri", label: "Fri" },
  { value: "sat", label: "Sat" },
  { value: "sun", label: "Sun" },
];

const PERSONAS = [
  { value: "casual_browser", label: "Casual Browser" },
  { value: "deep_reader", label: "Deep Reader" },
  { value: "fast_scroller", label: "Fast Scroller" },
  { value: "power_user", label: "Power User" },
];

const statusVariant: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  active: "default",
  paused: "secondary",
  logged_out: "destructive",
  error: "destructive",
};

function formatHour(h: number) {
  return `${h.toString().padStart(2, "0")}:00`;
}

function formatDateTime(iso: string | null) {
  if (!iso) return "\u2014";
  return new Date(iso).toLocaleString([], {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

function durationStr(start: string | null, end: string | null) {
  if (!start || !end) return "\u2014";
  const ms = new Date(end).getTime() - new Date(start).getTime();
  const secs = Math.round(ms / 1000);
  if (secs < 60) return `${secs}s`;
  return `${Math.floor(secs / 60)}m ${secs % 60}s`;
}

function parseLikeRangeValue(value: string): number | null {
  if (!value.trim()) return null;
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 0) {
    return null;
  }
  return parsed;
}

function getLikeRangeError(minLikes: number | null, maxLikes: number | null) {
  if (minLikes === null || maxLikes === null) {
    return "Enter non-negative whole numbers for both range values.";
  }
  if (minLikes > maxLikes) {
    return "Min likes / day cannot exceed max likes / day.";
  }
  return null;
}

export default function AccountDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [likeRangeDraft, setLikeRangeDraft] = useState({ min: "", max: "" });
  const workerStatus = useWorkerStatus();
  const { jobEvents } = useWebSocket();

  const { data: account, isLoading: accountLoading } = useQuery<Account>({
    queryKey: ["account", id],
    queryFn: () => getAccount(id!),
    enabled: !!id,
  });

  const { data: jobs, isLoading: jobsLoading } = useQuery<WarmupJob[]>({
    queryKey: ["account-jobs", id],
    queryFn: () => getAccountJobs(id!),
    enabled: !!id,
  });

  const { data: stats } = useQuery<DailyStats[]>({
    queryKey: ["account-stats", id],
    queryFn: () => getAccountStats(id!),
    enabled: !!id,
  });

  useEffect(() => {
    if (!account) {
      return;
    }
    setLikeRangeDraft({
      min: String(account.daily_like_target_min),
      max: String(account.daily_like_target_max),
    });
  }, [account]);

  const updateMutation = useMutation({
    mutationFn: (data: Parameters<typeof updateAccount>[1]) =>
      updateAccount(id!, data),
    onSuccess: () => {
      toast.success("Account updated");
      queryClient.invalidateQueries({ queryKey: ["account", id] });
      queryClient.invalidateQueries({ queryKey: ["accounts"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteMutation = useMutation({
    mutationFn: () => deleteAccount(id!),
    onSuccess: () => {
      toast.success("Account deleted");
      navigate("/accounts");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const verifyMutation = useMutation({
    mutationFn: () => verifyLogin(id!),
    onSuccess: () => toast.success("Login check dispatched — waiting for worker"),
    onError: (err: Error) => toast.error(err.message),
  });

  const scheduleMutation = useMutation({
    mutationFn: () => scheduleAccount(id!, true),
    onSuccess: () => {
      toast.success("Warmup session scheduled — dispatcher will pick it up shortly");
      queryClient.invalidateQueries({ queryKey: ["account-jobs", id] });
      queryClient.invalidateQueries({ queryKey: ["today-schedule"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  function handleTogglePause() {
    if (!account) return;
    const newStatus = account.status === "active" ? "paused" : "active";
    updateMutation.mutate({ status: newStatus });
  }

  if (accountLoading) {
    return (
      <div className="p-6 space-y-4">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-60 w-full" />
      </div>
    );
  }

  if (!account) {
    return (
      <div className="p-6">
        <p className="text-muted-foreground">Account not found.</p>
      </div>
    );
  }

  // Filter live progress for this account
  const liveActions = jobEvents.filter((event) => event.account_id === id);
  const isRunning = (jobs ?? []).some((j) => j.status === "running");
  const recentJobs = (jobs ?? []).slice(0, 20);
  const todaySelectedLikeTarget = getTodaySelectedLikeTarget(account, jobs ?? []);
  const minLikeRangeValue = parseLikeRangeValue(likeRangeDraft.min);
  const maxLikeRangeValue = parseLikeRangeValue(likeRangeDraft.max);
  const likeRangeError = getLikeRangeError(minLikeRangeValue, maxLikeRangeValue);
  const likeRangeDirty =
    minLikeRangeValue !== null &&
    maxLikeRangeValue !== null &&
    (
      minLikeRangeValue !== account.daily_like_target_min ||
      maxLikeRangeValue !== account.daily_like_target_max
    );

  function saveLikeRange() {
    if (
      likeRangeError ||
      minLikeRangeValue === null ||
      maxLikeRangeValue === null
    ) {
      return;
    }

    updateMutation.mutate({
      daily_like_target_min: minLikeRangeValue,
      daily_like_target_max: maxLikeRangeValue,
    });
  }

  return (
    <div className="p-6 space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-4">
          <Button variant="ghost" size="icon-sm" onClick={() => navigate("/accounts")}>
            <ArrowLeft className="size-4" />
          </Button>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-2xl font-bold">{account.name}</h1>
              <Badge variant={statusVariant[account.status] ?? "outline"}>
                {account.status === "logged_out" ? "Logged Out" : account.status}
              </Badge>
            </div>
            <p className="text-sm text-muted-foreground">{account.email}</p>
          </div>
        </div>
        {account.status === "active" && (
          <Button
            onClick={() => scheduleMutation.mutate()}
            disabled={scheduleMutation.isPending}
          >
            {scheduleMutation.isPending ? (
              <Loader2 className="size-4 mr-1.5 animate-spin" />
            ) : (
              <CalendarPlus className="size-4 mr-1.5" />
            )}
            Schedule Now
          </Button>
        )}
      </div>

      {/* Logged-out banner */}
      {account.status === "logged_out" && (
        <Card className="border-red-500/30 bg-red-500/5">
          <CardContent className="flex items-start gap-3 py-4">
            <AlertTriangle className="size-5 text-red-500 mt-0.5 shrink-0" />
            <div className="flex-1">
              <p className="text-sm font-medium">This account is logged out</p>
              <p className="text-xs text-muted-foreground mt-1">
                Automation is paused. Please log in manually through Multilogin,
                then click "Verify Login" to resume.
              </p>
            </div>
            <Button
              size="sm"
              onClick={() => verifyMutation.mutate()}
              disabled={verifyMutation.isPending}
            >
              {verifyMutation.isPending ? (
                <Loader2 className="size-4 mr-1 animate-spin" />
              ) : (
                <ShieldCheck className="size-4 mr-1" />
              )}
              Verify Login
            </Button>
          </CardContent>
        </Card>
      )}

      {/* Live progress */}
      {(isRunning || liveActions.length > 0) && (
        <Card className="border-blue-500/30">
          <CardHeader className="pb-2">
            <CardTitle className="text-base flex items-center gap-2">
              <Loader2 className="size-4 animate-spin text-blue-500" />
              Live Session
            </CardTitle>
          </CardHeader>
          <CardContent>
            <RuntimeModeBadges workerStatus={workerStatus} className="mb-3" />
            <LiveExecutionFeed
              events={liveActions}
              emptyMessage="Waiting for worker events..."
            />
          </CardContent>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Settings Card */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Settings</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Persona</label>
                <Select value={account.persona_type} onValueChange={(value) => value && updateMutation.mutate({ persona_type: value })}>
                  <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {PERSONAS.map((persona) => <SelectItem key={persona.value} value={persona.value}>{persona.label}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Timezone</label>
                <Select value={account.timezone} onValueChange={(value) => value && updateMutation.mutate({ timezone: value })}>
                  <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {TIMEZONES.map((tz) => <SelectItem key={tz} value={tz}>{tz}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Warmup Stage (Week)</label>
                <Input
                  type="number" min={1} max={4} value={account.warmup_week}
                  onChange={(e) => updateMutation.mutate({ warmup_week: Number(e.target.value) })}
                />
                <p className="text-xs text-muted-foreground">
                  Controls how conservative the planner is. Lower stages stay more passive; later
                  stages allow more engagement. You should not need to adjust this every day.
                </p>
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Window Start</label>
                <Select value={String(account.active_window_start)} onValueChange={(v) => updateMutation.mutate({ active_window_start: Number(v) })}>
                  <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {Array.from({ length: 24 }, (_, i) => <SelectItem key={i} value={String(i)}>{formatHour(i)}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-muted-foreground">Window End</label>
                <Select value={String(account.active_window_end)} onValueChange={(v) => updateMutation.mutate({ active_window_end: Number(v) })}>
                  <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {Array.from({ length: 24 }, (_, i) => <SelectItem key={i} value={String(i)}>{formatHour(i)}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Active Days</label>
              <div className="flex gap-1.5 flex-wrap">
                {DAYS.map((day) => (
                  <button key={day.value} type="button"
                    onClick={() => {
                      const newDays = account.active_days.includes(day.value)
                        ? account.active_days.filter((d) => d !== day.value)
                        : [...account.active_days, day.value];
                      updateMutation.mutate({ active_days: newDays });
                    }}
                    className={`px-3 py-1 text-xs rounded-md border transition-colors ${
                      account.active_days.includes(day.value)
                        ? "bg-primary text-primary-foreground border-primary"
                        : "bg-background text-muted-foreground border-input hover:bg-muted"
                    }`}
                  >
                    {day.label}
                  </button>
                ))}
              </div>
            </div>
            <div className="rounded-lg border bg-muted/20 p-3 space-y-3">
              <div className="space-y-1">
                <p className="text-xs font-medium text-muted-foreground">
                  Persistent Likes / Day Range
                </p>
                <p className="text-xs text-muted-foreground">
                  Set this range once for the account. The planner automatically chooses today&apos;s
                  target from it and may still lower that target because of warmup stage,
                  passive-only sessions, skip days, persona behavior, or safety rules.
                </p>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-muted-foreground">
                    Min likes / day
                  </label>
                  <Input
                    type="number"
                    min={0}
                    step={1}
                    value={likeRangeDraft.min}
                    onChange={(e) =>
                      setLikeRangeDraft((current) => ({
                        ...current,
                        min: e.target.value,
                      }))
                    }
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-muted-foreground">
                    Max likes / day
                  </label>
                  <Input
                    type="number"
                    min={0}
                    step={1}
                    value={likeRangeDraft.max}
                    onChange={(e) =>
                      setLikeRangeDraft((current) => ({
                        ...current,
                        max: e.target.value,
                      }))
                    }
                  />
                </div>
              </div>
              {likeRangeError && (
                <p className="text-xs text-destructive">{likeRangeError}</p>
              )}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs text-muted-foreground">
                  Today&apos;s selected target stays read-only below for visibility.
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={saveLikeRange}
                  disabled={
                    updateMutation.isPending ||
                    !likeRangeDirty ||
                    !!likeRangeError
                  }
                >
                  Save Like Range
                </Button>
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border bg-muted/30 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-medium text-muted-foreground">
                      Configured Like Range
                    </p>
                    <Badge variant="outline">Persistent</Badge>
                  </div>
                  <p className="mt-1 text-sm font-medium">
                    {account.daily_like_target_min} - {account.daily_like_target_max} likes / day
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    This is the persistent range you configure once. The planner
                    chooses today&apos;s target automatically and may lower it
                    because of warmup stage, passive-only sessions, skip days,
                    or safety rules.
                  </p>
                </div>
                <div className="rounded-lg border bg-muted/30 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-medium text-muted-foreground">
                      Today&apos;s Selected Target
                    </p>
                    <Badge variant="secondary">Read-only</Badge>
                  </div>
                  <p className="mt-1 text-sm font-medium">
                    {todaySelectedLikeTarget ?? "Not planned yet"}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Auto-generated by the planner from the configured range.
                    It is shown for visibility only and is not manually edited
                    here.
                  </p>
                </div>
            </div>
            <div className="rounded-lg border bg-muted/40 p-3 text-xs text-muted-foreground space-y-1">
              <p>Cooldown until: {formatDateTime(account.cooldown_until)}</p>
              <p>Quarantine until: {formatDateTime(account.quarantined_until)}</p>
              <p>Last checkpoint: {formatDateTime(account.last_checkpoint_at)}</p>
              <p>Consecutive failures: {account.consecutive_failures}</p>
            </div>
          </CardContent>
        </Card>

        {/* Action History Chart */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Action History (14 days)</CardTitle>
          </CardHeader>
          <CardContent>
            {!stats?.length ? (
              <p className="text-sm text-muted-foreground">No action data yet.</p>
            ) : (
              <ResponsiveContainer width="100%" height={250}>
                <BarChart data={stats}>
                  <CartesianGrid strokeDasharray="3 3" className="stroke-border" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} tickFormatter={(v) => { const d = new Date(v); return `${d.getMonth() + 1}/${d.getDate()}`; }} />
                  <YAxis tick={{ fontSize: 11 }} allowDecimals={false} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="likes" fill="var(--color-chart-1)" name="Likes" />
                  <Bar dataKey="views" fill="var(--color-chart-2)" name="Views" />
                  <Bar dataKey="scrolls" fill="var(--color-chart-3)" name="Scrolls" />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      {account.safety_warnings.length > 0 && (
        <Card className="border-amber-500/30 bg-amber-500/5">
          <CardHeader>
            <CardTitle className="text-base">Safety Warnings</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {account.safety_warnings.map((warning) => (
              <div key={warning.code} className="flex gap-3 rounded-lg border bg-background/70 p-3">
                <AlertTriangle className="mt-0.5 size-4 text-amber-600" />
                <div>
                  <p className="text-sm font-medium">{warning.code.replaceAll("_", " ")}</p>
                  <p className="text-xs text-muted-foreground">{warning.message}</p>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Recent Jobs */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Recent Jobs</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {jobsLoading ? (
            <div className="p-4 space-y-3">
              {[1, 2, 3].map((i) => <Skeleton key={i} className="h-10 w-full" />)}
            </div>
          ) : !recentJobs.length ? (
            <p className="text-sm text-muted-foreground p-4">No jobs recorded yet.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Scheduled</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Like Target</TableHead>
                  <TableHead>Duration</TableHead>
                  <TableHead>Actions</TableHead>
                  <TableHead className="text-right">Details</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {recentJobs.map((job) => (
                  <TableRow key={job.id}>
                    <TableCell className="text-xs">{formatDateTime(job.scheduled_at)}</TableCell>
                    <TableCell>
                      <span className="text-xs text-muted-foreground">
                        {formatJobType(job.job_type)}
                      </span>
                    </TableCell>
                    <TableCell>
                      <JobStatusBadge status={job.status} />
                    </TableCell>
                    <TableCell className="text-xs">
                      {job.daily_like_target_selected ?? "\u2014"}
                    </TableCell>
                    <TableCell className="text-xs">{durationStr(job.started_at, job.completed_at)}</TableCell>
                    <TableCell className="text-xs">
                      {summarizeExecutedActions(job.executed_actions)}
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setSelectedJobId(job.id)}
                      >
                        <Eye className="size-3.5" />
                        Inspect
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Danger Zone */}
      <Card className="border-destructive/30">
        <CardHeader>
          <CardTitle className="text-base text-destructive">Danger Zone</CardTitle>
        </CardHeader>
        <CardContent className="flex gap-3">
          <Button variant="outline" onClick={handleTogglePause} disabled={updateMutation.isPending}>
            {account.status === "active" ? (
              <><Pause className="size-4 mr-1" />Pause Account</>
            ) : (
              <><Play className="size-4 mr-1" />Resume Account</>
            )}
          </Button>
          <Button variant="destructive" onClick={() => setDeleteOpen(true)}>
            <Trash2 className="size-4 mr-1" />Delete Account
          </Button>
        </CardContent>
      </Card>

      {/* Delete Confirmation */}
      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Delete Account</DialogTitle>
            <DialogDescription>
              Are you sure you want to delete "{account.name}"? All associated
              jobs and data will be permanently removed.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteOpen(false)}>Cancel</Button>
            <Button variant="destructive" onClick={() => deleteMutation.mutate()} disabled={deleteMutation.isPending}>
              {deleteMutation.isPending ? "Deleting..." : "Delete"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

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
