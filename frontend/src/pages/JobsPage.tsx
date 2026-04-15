import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Eye } from "lucide-react";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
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
import { JobInspectorDialog } from "@/components/JobInspectorDialog";
import { JobStatusBadge } from "@/components/JobStatusBadge";
import { ApiError, getAccounts, getJobs, getUpcomingJobs } from "@/lib/api";
import {
  formatDateTime,
  formatJobType,
  summarizeExecutedActions,
} from "@/lib/job-utils";
import type { PaginatedJobs, WarmupJob } from "@/types";

const STATUS_OPTIONS = [
  "all",
  "pending",
  "dispatched",
  "running",
  "completed",
  "failed",
  "skipped",
];

function SelectedLikeTarget({ job }: { job: WarmupJob }) {
  if (
    job.daily_like_target_selected === null ||
    job.daily_like_target_selected === undefined
  ) {
    return <span className="text-muted-foreground">\u2014</span>;
  }

  return (
    <div className="text-xs">
      <p className="font-medium">{job.daily_like_target_selected}</p>
      <p className="text-muted-foreground">
        Session {job.session_like_target ?? 0}
      </p>
    </div>
  );
}

function JobInspectorButton({
  jobId,
  onOpen,
}: {
  jobId: string;
  onOpen: (jobId: string) => void;
}) {
  return (
    <Button variant="ghost" size="sm" onClick={() => onOpen(jobId)}>
      <Eye className="size-3.5" />
      Inspect
    </Button>
  );
}

export default function JobsPage() {
  const [statusFilter, setStatusFilter] = useState("all");
  const [accountFilter, setAccountFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);

  const { data: accounts } = useQuery({
    queryKey: ["accounts"],
    queryFn: getAccounts,
  });

  const {
    data: upcomingJobs,
    error: upcomingError,
    isLoading: upcomingLoading,
    refetch: refetchUpcomingJobs,
  } = useQuery({
    queryKey: ["upcoming-jobs", accountFilter],
    queryFn: () =>
      getUpcomingJobs({
        limit: 25,
        account_id: accountFilter !== "all" ? accountFilter : undefined,
      }),
    retry: false,
  });

  const { data, isLoading } = useQuery<PaginatedJobs>({
    queryKey: ["jobs", statusFilter, accountFilter, page],
    queryFn: () =>
      getJobs({
        status: statusFilter,
        account_id: accountFilter,
        page,
        per_page: 20,
      }),
  });

  const jobs = data?.items ?? [];
  const totalPages = data?.pages ?? 1;
  const upcomingErrorMessage =
    upcomingError instanceof ApiError
      ? `${upcomingError.status} while loading ${upcomingError.path}`
      : upcomingError instanceof Error
        ? upcomingError.message
        : null;

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Jobs</h1>
        <p className="text-sm text-muted-foreground">
          Review upcoming warmup sessions, inspect planner output, and track
          lifecycle outcomes.
        </p>
      </div>

      <div className="flex gap-3 flex-wrap">
        <Select
          value={statusFilter}
          onValueChange={(value) => {
            setStatusFilter(value ?? "all");
            setPage(1);
          }}
        >
          <SelectTrigger className="w-36">
            <SelectValue placeholder="Status" />
          </SelectTrigger>
          <SelectContent>
            {STATUS_OPTIONS.map((status) => (
              <SelectItem key={status} value={status}>
                {status === "all" ? "All statuses" : status}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select
          value={accountFilter}
          onValueChange={(value) => {
            setAccountFilter(value ?? "all");
            setPage(1);
          }}
        >
          <SelectTrigger className="w-48">
            <SelectValue placeholder="Account" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All accounts</SelectItem>
            {(accounts ?? []).map((account) => (
              <SelectItem key={account.id} value={account.id}>
                {account.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Upcoming Schedule</CardTitle>
          <CardDescription>
            Future scheduled jobs with planner-selected daily targets and skip
            metadata when present.
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {upcomingLoading ? (
            <div className="p-4 space-y-3">
              {[1, 2, 3].map((index) => (
                <Skeleton key={index} className="h-12 w-full" />
              ))}
            </div>
          ) : upcomingErrorMessage ? (
            <div className="p-4 space-y-3">
              <div className="rounded-lg border border-destructive/20 bg-destructive/5 px-3 py-3">
                <p className="text-sm font-medium">
                  Upcoming schedule could not be loaded.
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  {upcomingErrorMessage}
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  void refetchUpcomingJobs();
                }}
              >
                Retry
              </Button>
            </div>
          ) : !(upcomingJobs ?? []).length ? (
            <p className="p-4 text-sm text-muted-foreground">
              No upcoming jobs scheduled.
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Account</TableHead>
                  <TableHead>Scheduled</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Like Target</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Skipped</TableHead>
                  <TableHead className="text-right">Details</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {upcomingJobs?.map((job) => (
                  <TableRow key={job.id}>
                    <TableCell className="font-medium">
                      {job.account_name ?? "\u2014"}
                    </TableCell>
                    <TableCell className="text-xs">
                      {formatDateTime(job.scheduled_at)}
                    </TableCell>
                    <TableCell className="text-xs">
                      {formatJobType(job.job_type)}
                    </TableCell>
                    <TableCell>
                      <SelectedLikeTarget job={job} />
                    </TableCell>
                    <TableCell>
                      <JobStatusBadge status={job.status} />
                    </TableCell>
                    <TableCell className="text-xs">
                      {job.skip_reason ? job.skip_reason : "\u2014"}
                    </TableCell>
                    <TableCell className="text-right">
                      <JobInspectorButton
                        jobId={job.id}
                        onOpen={setSelectedJobId}
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Job History</CardTitle>
          <CardDescription>
            Completed, running, skipped, and failed jobs with plan metadata and
            execution outcomes.
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-4 space-y-3">
              {[1, 2, 3, 4, 5].map((index) => (
                <Skeleton key={index} className="h-12 w-full" />
              ))}
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Account</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Scheduled</TableHead>
                  <TableHead>Like Target</TableHead>
                  <TableHead>Executed</TableHead>
                  <TableHead>Error / Skip</TableHead>
                  <TableHead className="text-right">Details</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {jobs.length === 0 ? (
                  <TableRow>
                    <TableCell
                      colSpan={8}
                      className="text-center text-muted-foreground py-8"
                    >
                      No jobs found.
                    </TableCell>
                  </TableRow>
                ) : (
                  jobs.map((job) => (
                    <TableRow key={job.id}>
                      <TableCell className="font-medium text-sm">
                        {job.account_name ?? "\u2014"}
                      </TableCell>
                      <TableCell className="text-xs">
                        {formatJobType(job.job_type)}
                      </TableCell>
                      <TableCell>
                        <JobStatusBadge status={job.status} />
                      </TableCell>
                      <TableCell className="text-xs">
                        {formatDateTime(job.scheduled_at)}
                      </TableCell>
                      <TableCell>
                        <SelectedLikeTarget job={job} />
                      </TableCell>
                      <TableCell className="text-xs">
                        {summarizeExecutedActions(job.executed_actions)}
                      </TableCell>
                      <TableCell className="max-w-60 text-xs text-muted-foreground">
                        {job.skip_reason ?? job.error ?? "\u2014"}
                      </TableCell>
                      <TableCell className="text-right">
                        <JobInspectorButton
                          jobId={job.id}
                          onOpen={setSelectedJobId}
                        />
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-2">
          <Button
            variant="outline"
            size="icon-sm"
            disabled={page <= 1}
            onClick={() => setPage((currentPage) => currentPage - 1)}
          >
            <ChevronLeft className="size-4" />
          </Button>
          <span className="text-sm text-muted-foreground">
            Page {page} of {totalPages}
          </span>
          <Button
            variant="outline"
            size="icon-sm"
            disabled={page >= totalPages}
            onClick={() => setPage((currentPage) => currentPage + 1)}
          >
            <ChevronRight className="size-4" />
          </Button>
        </div>
      )}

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
