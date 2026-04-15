import { useNavigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  XCircle,
  WifiOff,
  CheckCircle,
  Bell,
  CheckCheck,
} from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { getNotifications, markAllNotificationsRead } from "@/lib/api";

const typeIcon: Record<string, { icon: typeof Bell; color: string }> = {
  logged_out: { icon: AlertTriangle, color: "text-red-500" },
  job_failed: { icon: XCircle, color: "text-red-500" },
  worker_offline: { icon: WifiOff, color: "text-orange-500" },
  warmup_complete: { icon: CheckCircle, color: "text-green-500" },
};

function relativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export default function NotificationsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const { data: notifications, isLoading } = useQuery({
    queryKey: ["notifications"],
    queryFn: getNotifications,
  });

  const markAllMutation = useMutation({
    mutationFn: markAllNotificationsRead,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
      queryClient.invalidateQueries({ queryKey: ["unread-count"] });
    },
  });

  const unreadCount = notifications?.filter((n) => !n.read).length ?? 0;

  return (
    <div className="p-6 space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Notifications</h1>
        {unreadCount > 0 && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => markAllMutation.mutate()}
            disabled={markAllMutation.isPending}
          >
            <CheckCheck className="size-4 mr-1" />
            Mark all as read
          </Button>
        )}
      </div>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-4 space-y-3">
              {[1, 2, 3, 4].map((i) => (
                <Skeleton key={i} className="h-14 w-full" />
              ))}
            </div>
          ) : !notifications?.length ? (
            <div className="p-8 text-center text-muted-foreground">
              <Bell className="size-8 mx-auto mb-2 opacity-50" />
              <p>No notifications yet.</p>
            </div>
          ) : (
            <div className="divide-y">
              {notifications.map((n) => {
                const t = typeIcon[n.type] ?? {
                  icon: Bell,
                  color: "text-muted-foreground",
                };
                const Icon = t.icon;
                return (
                  <div
                    key={n.id}
                    className={`flex items-start gap-3 px-4 py-3 transition-colors ${
                      !n.read ? "bg-blue-500/5" : ""
                    } ${n.account_id ? "cursor-pointer hover:bg-muted/50" : ""}`}
                    onClick={() => {
                      if (n.account_id) {
                        navigate(`/accounts/${n.account_id}`);
                      }
                    }}
                  >
                    <div className="relative mt-0.5 shrink-0">
                      {!n.read && (
                        <span className="absolute -left-1.5 top-0 size-1.5 rounded-full bg-blue-500" />
                      )}
                      <Icon className={`size-4 ${t.color}`} />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-sm">{n.message}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">
                        {relativeTime(n.created_at)}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
