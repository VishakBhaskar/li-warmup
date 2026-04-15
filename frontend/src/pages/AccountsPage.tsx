import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus, Pencil, Trash2, Search } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
  DialogDescription,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  getAccounts,
  createAccount,
  updateAccount,
  deleteAccount,
} from "@/lib/api";
import type { Account, AccountCreate, AccountUpdate } from "@/types";

const TIMEZONES = [
  "UTC",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "America/Anchorage",
  "America/Phoenix",
  "America/Toronto",
  "America/Vancouver",
  "America/Mexico_City",
  "America/Bogota",
  "America/Sao_Paulo",
  "America/Buenos_Aires",
  "America/Santiago",
  "Europe/London",
  "Europe/Paris",
  "Europe/Berlin",
  "Europe/Madrid",
  "Europe/Rome",
  "Europe/Amsterdam",
  "Europe/Brussels",
  "Europe/Zurich",
  "Europe/Vienna",
  "Europe/Warsaw",
  "Europe/Prague",
  "Europe/Stockholm",
  "Europe/Oslo",
  "Europe/Helsinki",
  "Europe/Athens",
  "Europe/Bucharest",
  "Europe/Istanbul",
  "Europe/Moscow",
  "Europe/Kiev",
  "Asia/Dubai",
  "Asia/Karachi",
  "Asia/Kolkata",
  "Asia/Dhaka",
  "Asia/Bangkok",
  "Asia/Singapore",
  "Asia/Hong_Kong",
  "Asia/Shanghai",
  "Asia/Seoul",
  "Asia/Tokyo",
  "Asia/Jakarta",
  "Asia/Manila",
  "Australia/Sydney",
  "Australia/Melbourne",
  "Australia/Perth",
  "Pacific/Auckland",
  "Pacific/Honolulu",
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

const STATUS_FILTERS = ["all", "active", "paused", "logged_out", "error"];

const statusVariant: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  active: "default",
  paused: "secondary",
  logged_out: "destructive",
  error: "destructive",
};

function formatHour(h: number) {
  return `${h.toString().padStart(2, "0")}:00`;
}

function getLikeRangeError(minLikes: number, maxLikes: number) {
  if (minLikes < 0 || maxLikes < 0) {
    return "Daily like range values must be non-negative.";
  }
  if (minLikes > maxLikes) {
    return "Minimum likes per day cannot exceed the maximum.";
  }
  return null;
}

const emptyForm = {
  name: "",
  email: "",
  multilogin_profile_id: "",
  multilogin_folder_id: "",
  timezone: "UTC",
  active_window_start: 9,
  active_window_end: 17,
  active_days: ["mon", "tue", "wed", "thu", "fri"],
  daily_like_target_min: 0,
  daily_like_target_max: 2,
  persona_type: "casual_browser",
  status: "active",
};

export default function AccountsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [modalOpen, setModalOpen] = useState(false);
  const [editingAccount, setEditingAccount] = useState<Account | null>(null);
  const [form, setForm] = useState({ ...emptyForm });
  const [deleteConfirm, setDeleteConfirm] = useState<Account | null>(null);

  const { data: accounts, isLoading } = useQuery({
    queryKey: ["accounts"],
    queryFn: getAccounts,
  });

  const createMutation = useMutation({
    mutationFn: (data: AccountCreate) => createAccount(data),
    onSuccess: () => {
      toast.success("Account created successfully");
      queryClient.invalidateQueries({ queryKey: ["accounts"] });
      closeModal();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: AccountUpdate }) =>
      updateAccount(id, data),
    onSuccess: () => {
      toast.success("Account updated successfully");
      queryClient.invalidateQueries({ queryKey: ["accounts"] });
      closeModal();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteMutation = useMutation({
    mutationFn: deleteAccount,
    onSuccess: () => {
      toast.success("Account deleted");
      queryClient.invalidateQueries({ queryKey: ["accounts"] });
      setDeleteConfirm(null);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  function openCreate() {
    setEditingAccount(null);
    setForm({ ...emptyForm });
    setModalOpen(true);
  }

  function openEdit(account: Account) {
    setEditingAccount(account);
    setForm({
      name: account.name,
      email: account.email,
      multilogin_profile_id: account.multilogin_profile_id,
      multilogin_folder_id: account.multilogin_folder_id,
      timezone: account.timezone,
      active_window_start: account.active_window_start,
      active_window_end: account.active_window_end,
      active_days: [...account.active_days],
      daily_like_target_min: account.daily_like_target_min,
      daily_like_target_max: account.daily_like_target_max,
      persona_type: account.persona_type,
      status: account.status,
    });
    setModalOpen(true);
  }

  function closeModal() {
    setModalOpen(false);
    setEditingAccount(null);
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const error = getLikeRangeError(
      form.daily_like_target_min,
      form.daily_like_target_max,
    );
    if (error) {
      toast.error(error);
      return;
    }
    if (editingAccount) {
      updateMutation.mutate({
        id: editingAccount.id,
        data: {
          name: form.name,
          email: form.email,
          multilogin_profile_id: form.multilogin_profile_id,
          multilogin_folder_id: form.multilogin_folder_id,
          timezone: form.timezone,
          active_window_start: form.active_window_start,
          active_window_end: form.active_window_end,
          active_days: form.active_days,
          daily_like_target_min: form.daily_like_target_min,
          daily_like_target_max: form.daily_like_target_max,
          persona_type: form.persona_type,
          status: form.status,
        },
      });
    } else {
      createMutation.mutate({
        name: form.name,
        email: form.email,
        multilogin_profile_id: form.multilogin_profile_id,
        multilogin_folder_id: form.multilogin_folder_id,
        timezone: form.timezone,
        active_window_start: form.active_window_start,
        active_window_end: form.active_window_end,
        active_days: form.active_days,
        daily_like_target_min: form.daily_like_target_min,
        daily_like_target_max: form.daily_like_target_max,
        persona_type: form.persona_type,
      });
    }
  }

  function toggleDay(day: string) {
    setForm((prev) => ({
      ...prev,
      active_days: prev.active_days.includes(day)
        ? prev.active_days.filter((d) => d !== day)
        : [...prev.active_days, day],
    }));
  }

  const filtered = (accounts ?? []).filter((a) => {
    if (statusFilter !== "all" && a.status !== statusFilter) return false;
    if (
      search &&
      !a.name.toLowerCase().includes(search.toLowerCase()) &&
      !a.email.toLowerCase().includes(search.toLowerCase())
    )
      return false;
    return true;
  });

  const isSubmitting = createMutation.isPending || updateMutation.isPending;
  const likeRangeError = getLikeRangeError(
    form.daily_like_target_min,
    form.daily_like_target_max,
  );

  return (
    <div className="p-6 space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Accounts</h1>
        <Button onClick={openCreate}>
          <Plus className="size-4 mr-1" />
          Add Account
        </Button>
      </div>

      {/* Filters */}
      <div className="flex gap-3 flex-wrap">
        <div className="relative">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 size-4 text-muted-foreground" />
          <Input
            placeholder="Search accounts..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="pl-8 w-60"
          />
        </div>
        <Select value={statusFilter} onValueChange={(value) => setStatusFilter(value ?? "all")}>
          <SelectTrigger className="w-36">
            <SelectValue placeholder="Filter status" />
          </SelectTrigger>
          <SelectContent>
            {STATUS_FILTERS.map((s) => (
              <SelectItem key={s} value={s}>
                {s === "all" ? "All statuses" : s.replace("_", " ")}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {/* Table */}
      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-4 space-y-3">
              {[1, 2, 3, 4].map((i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Email</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Persona</TableHead>
                  <TableHead>Configured Like Range</TableHead>
                  <TableHead>Timezone</TableHead>
                  <TableHead>Active Window</TableHead>
                  <TableHead>Warmup Stage</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filtered.length === 0 ? (
                  <TableRow>
                    <TableCell
                      colSpan={9}
                      className="text-center text-muted-foreground py-8"
                    >
                      No accounts found.
                    </TableCell>
                  </TableRow>
                ) : (
                  filtered.map((account) => (
                    <TableRow
                      key={account.id}
                      className="cursor-pointer"
                      onClick={() => navigate(`/accounts/${account.id}`)}
                    >
                      <TableCell className="font-medium">
                        {account.name}
                      </TableCell>
                      <TableCell>{account.email}</TableCell>
                      <TableCell>
                        <Badge
                          variant={statusVariant[account.status] ?? "outline"}
                        >
                          {account.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-xs">
                        {account.persona_type.replace("_", " ")}
                      </TableCell>
                      <TableCell className="text-xs">
                        {account.daily_like_target_min}-{account.daily_like_target_max}
                      </TableCell>
                      <TableCell className="text-xs">
                        {account.timezone}
                      </TableCell>
                      <TableCell className="text-xs">
                        {formatHour(account.active_window_start)}–
                        {formatHour(account.active_window_end)}
                      </TableCell>
                      <TableCell>Week {account.warmup_week}</TableCell>
                      <TableCell className="text-right">
                        <div className="flex justify-end gap-1">
                          <Button
                            variant="ghost"
                            size="icon-sm"
                            onClick={(e) => {
                              e.stopPropagation();
                              openEdit(account);
                            }}
                          >
                            <Pencil className="size-3.5" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon-sm"
                            onClick={(e) => {
                              e.stopPropagation();
                              setDeleteConfirm(account);
                            }}
                          >
                            <Trash2 className="size-3.5 text-destructive" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Add / Edit Modal */}
      <Dialog open={modalOpen} onOpenChange={setModalOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>
              {editingAccount ? "Edit Account" : "Add Account"}
            </DialogTitle>
            <DialogDescription>
              {editingAccount
                ? "Update the account settings below."
                : "Fill in the details to create a new account."}
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="text-sm font-medium">Name *</label>
                <Input
                  required
                  value={form.name}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, name: e.target.value }))
                  }
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-sm font-medium">Email *</label>
                <Input
                  required
                  type="email"
                  value={form.email}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, email: e.target.value }))
                  }
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-sm font-medium">
                  Multilogin Profile ID *
                </label>
                <Input
                  required
                  value={form.multilogin_profile_id}
                  onChange={(e) =>
                    setForm((f) => ({
                      ...f,
                      multilogin_profile_id: e.target.value,
                    }))
                  }
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-sm font-medium">
                  Multilogin Folder ID *
                </label>
                <Input
                  required
                  value={form.multilogin_folder_id}
                  onChange={(e) =>
                    setForm((f) => ({
                      ...f,
                      multilogin_folder_id: e.target.value,
                    }))
                  }
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-sm font-medium">Persona</label>
              <Select
                value={form.persona_type}
                onValueChange={(value) =>
                  setForm((current) => ({ ...current, persona_type: value ?? current.persona_type }))
                }
              >
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {PERSONAS.map((persona) => (
                    <SelectItem key={persona.value} value={persona.value}>
                      {persona.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="rounded-lg border bg-muted/20 p-3 space-y-3">
              <div className="space-y-1">
                <p className="text-sm font-medium">Persistent likes / day range</p>
                <p className="text-xs text-muted-foreground">
                  Set this once for the account. The planner automatically chooses the
                  day&apos;s target from this range.
                </p>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label className="text-sm font-medium">
                    Min likes / day
                  </label>
                  <Input
                    type="number"
                    min={0}
                    step={1}
                    value={form.daily_like_target_min}
                    onChange={(e) =>
                      setForm((current) => ({
                        ...current,
                        daily_like_target_min: Number(e.target.value),
                      }))
                    }
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-sm font-medium">
                    Max likes / day
                  </label>
                  <Input
                    type="number"
                    min={0}
                    step={1}
                    value={form.daily_like_target_max}
                    onChange={(e) =>
                      setForm((current) => ({
                        ...current,
                        daily_like_target_max: Number(e.target.value),
                      }))
                    }
                  />
                </div>
              </div>
              <p>
                This is the persistent configured range. You do not edit today&apos;s selected
                target manually. The planner may still lower the target because of warmup stage,
                passive-only sessions, skip days, persona behavior, and safety rules.
              </p>
              {likeRangeError && (
                <p className="mt-2 text-destructive">{likeRangeError}</p>
              )}
            </div>

            <div className="space-y-1.5">
              <label className="text-sm font-medium">Timezone</label>
              <Select
                value={form.timezone}
                onValueChange={(value) =>
                  setForm((current) => ({ ...current, timezone: value ?? current.timezone }))
                }
              >
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {TIMEZONES.map((tz) => (
                    <SelectItem key={tz} value={tz}>
                      {tz}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="text-sm font-medium">
                  Active Window Start
                </label>
                <Select
                  value={String(form.active_window_start)}
                  onValueChange={(value) =>
                    setForm((current) => ({
                      ...current,
                      active_window_start: Number(value ?? current.active_window_start),
                    }))
                  }
                >
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {Array.from({ length: 24 }, (_, i) => (
                      <SelectItem key={i} value={String(i)}>
                        {formatHour(i)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <label className="text-sm font-medium">
                  Active Window End
                </label>
                <Select
                  value={String(form.active_window_end)}
                  onValueChange={(value) =>
                    setForm((current) => ({
                      ...current,
                      active_window_end: Number(value ?? current.active_window_end),
                    }))
                  }
                >
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {Array.from({ length: 24 }, (_, i) => (
                      <SelectItem key={i} value={String(i)}>
                        {formatHour(i)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-sm font-medium">Active Days</label>
              <div className="flex gap-1.5 flex-wrap">
                {DAYS.map((day) => (
                  <button
                    key={day.value}
                    type="button"
                    onClick={() => toggleDay(day.value)}
                    className={`px-3 py-1 text-xs rounded-md border transition-colors ${
                      form.active_days.includes(day.value)
                        ? "bg-primary text-primary-foreground border-primary"
                        : "bg-background text-muted-foreground border-input hover:bg-muted"
                    }`}
                  >
                    {day.label}
                  </button>
                ))}
              </div>
            </div>

            {editingAccount && (
              <div className="space-y-1.5">
                <label className="text-sm font-medium">Status</label>
                <Select
                  value={form.status}
                  onValueChange={(value) =>
                    setForm((current) => ({ ...current, status: value ?? current.status }))
                  }
                >
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="active">Active</SelectItem>
                    <SelectItem value="paused">Paused</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            )}

            <DialogFooter>
              <Button type="submit" disabled={isSubmitting || !!likeRangeError}>
                {isSubmitting
                  ? "Saving..."
                  : editingAccount
                    ? "Update Account"
                    : "Create Account"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Delete Confirmation */}
      <Dialog
        open={!!deleteConfirm}
        onOpenChange={(open) => !open && setDeleteConfirm(null)}
      >
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Delete Account</DialogTitle>
            <DialogDescription>
              Are you sure you want to delete "{deleteConfirm?.name}"? This
              action cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setDeleteConfirm(null)}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => deleteConfirm && deleteMutation.mutate(deleteConfirm.id)}
              disabled={deleteMutation.isPending}
            >
              {deleteMutation.isPending ? "Deleting..." : "Delete"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
