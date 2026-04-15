// @ts-nocheck
import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Copy,
  RefreshCw,
  Send,
  Wifi,
  WifiOff,
  Eye,
  EyeOff,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  getSettings,
  updateSetting,
  sendTestEmail,
  getWorkerStatus,
} from "@/lib/api";
import { useWorkerStatus } from "@/hooks/useWorkerStatus";

function PasswordInput({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
}) {
  const [show, setShow] = useState(false);
  return (
    <div className="relative">
      <Input
        type={show ? "text" : "password"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
      />
      <button
        type="button"
        className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
        onClick={() => setShow((s) => !s)}
      >
        {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
      </button>
    </div>
  );
}

function CopyField({ value, label }: { value: string; label: string }) {
  return (
    <div className="space-y-1.5">
      <label className="text-xs font-medium text-muted-foreground">
        {label}
      </label>
      <div className="flex gap-2">
        <Input readOnly value={value} className="font-mono text-xs" />
        <Button
          variant="outline"
          size="icon"
          onClick={() => {
            navigator.clipboard.writeText(value);
            toast.success("Copied to clipboard");
          }}
        >
          <Copy className="size-4" />
        </Button>
      </div>
    </div>
  );
}

export default function SettingsPage() {
  const queryClient = useQueryClient();
  const workerStatus = useWorkerStatus();
  const [regenOpen, setRegenOpen] = useState(false);

  // Local form state
  const [mlxEmail, setMlxEmail] = useState("");
  const [mlxPassword, setMlxPassword] = useState("");
  const [alertEmail, setAlertEmail] = useState("");
  const [resendKey, setResendKey] = useState("");
  const [maxConcurrent, setMaxConcurrent] = useState(1);
  const [sessionTimeout, setSessionTimeout] = useState(45);

  const { data: settings, isLoading } = useQuery({
    queryKey: ["settings"],
    queryFn: getSettings,
  });

  const { data: wsStatus } = useQuery({
    queryKey: ["worker-status"],
    queryFn: getWorkerStatus,
    refetchInterval: 30_000,
  });

  // Populate form when settings load
  const loaded = settings !== undefined;
  if (loaded && mlxEmail === "" && settings.multilogin_email?.value) {
    setMlxEmail(settings.multilogin_email.value);
  }
  if (loaded && alertEmail === "" && settings.alert_email?.value) {
    setAlertEmail(settings.alert_email.value);
  }
  if (loaded && settings.max_concurrent?.value) {
    const v = Number(settings.max_concurrent.value);
    if (maxConcurrent === 1 && v !== 1) setMaxConcurrent(v);
  }
  if (loaded && settings.session_timeout?.value) {
    const v = Number(settings.session_timeout.value);
    if (sessionTimeout === 45 && v !== 45) setSessionTimeout(v);
  }

  const saveMutation = useMutation({
    mutationFn: ({ key, value }: { key: string; value: string }) =>
      updateSetting(key, value),
    onSuccess: () => {
      toast.success("Setting saved");
      queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const testEmailMutation = useMutation({
    mutationFn: sendTestEmail,
    onSuccess: (data) => toast.success(data.message),
    onError: (err: Error) => toast.error(err.message),
  });

  const wsUrl = (() => {
    const base = import.meta.env.VITE_API_URL ?? window.location.origin;
    return base.replace(/^http/, "ws") + "/ws/worker?token=<YOUR_TOKEN>";
  })();

  return (
    <div className="p-6 space-y-6">
      <h1 className="text-2xl font-bold">Settings</h1>

      {/* Worker Configuration */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Worker Configuration</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex items-center gap-3">
            <span className="text-sm font-medium">Status:</span>
            {workerStatus.online ? (
              <Badge variant="default">
                <Wifi className="size-3 mr-1" /> Online
              </Badge>
            ) : (
              <Badge variant="destructive">
                <WifiOff className="size-3 mr-1" /> Offline
              </Badge>
            )}
            {(wsStatus as Record<string, unknown>)?.last_heartbeat && (
              <span className="text-xs text-muted-foreground">
                Last heartbeat:{" "}
                {new Date(
                  (wsStatus as Record<string, unknown>).last_heartbeat as string
                ).toLocaleTimeString()}
              </span>
            )}
          </div>

          <CopyField
            label="Worker WebSocket URL"
            value={wsUrl}
          />

          <div className="space-y-1.5">
            <label className="text-xs font-medium text-muted-foreground">
              Worker Secret Token
            </label>
            <div className="flex gap-2">
              <Input
                readOnly
                value="dev-secret-token"
                className="font-mono text-xs"
                type="password"
              />
              <Button
                variant="outline"
                size="sm"
                onClick={() => setRegenOpen(true)}
              >
                <RefreshCw className="size-4 mr-1" />
                Regenerate
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Multilogin Configuration */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Multilogin Configuration</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Multilogin Email
              </label>
              <Input
                value={mlxEmail}
                onChange={(e) => setMlxEmail(e.target.value)}
                placeholder="your@email.com"
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Multilogin Password
              </label>
              <PasswordInput
                value={mlxPassword}
                onChange={setMlxPassword}
                placeholder="Enter password"
              />
            </div>
          </div>
          <Button
            size="sm"
            onClick={() => {
              saveMutation.mutate({ key: "multilogin_email", value: mlxEmail });
              if (mlxPassword) {
                saveMutation.mutate({
                  key: "multilogin_password",
                  value: mlxPassword,
                });
              }
            }}
            disabled={saveMutation.isPending}
          >
            Save Multilogin Settings
          </Button>
        </CardContent>
      </Card>

      {/* Notification Preferences */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Email Notifications</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Alert Email Address
              </label>
              <Input
                value={alertEmail}
                onChange={(e) => setAlertEmail(e.target.value)}
                placeholder="alerts@example.com"
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Resend API Key
              </label>
              <PasswordInput
                value={resendKey}
                onChange={setResendKey}
                placeholder="re_xxxxx..."
              />
            </div>
          </div>
          <div className="flex gap-2">
            <Button
              size="sm"
              onClick={() => {
                saveMutation.mutate({ key: "alert_email", value: alertEmail });
                if (resendKey) {
                  saveMutation.mutate({
                    key: "resend_api_key",
                    value: resendKey,
                  });
                }
              }}
              disabled={saveMutation.isPending}
            >
              Save Email Settings
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => testEmailMutation.mutate()}
              disabled={testEmailMutation.isPending}
            >
              <Send className="size-4 mr-1" />
              Send Test Email
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Global Warmup Settings */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Global Warmup Settings</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Max Concurrent Profiles
              </label>
              <Input
                type="number"
                min={1}
                max={3}
                value={maxConcurrent}
                onChange={(e) => setMaxConcurrent(Number(e.target.value))}
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">
                Session Timeout (minutes)
              </label>
              <Input
                type="number"
                min={10}
                max={120}
                value={sessionTimeout}
                onChange={(e) => setSessionTimeout(Number(e.target.value))}
              />
            </div>
          </div>
          <Button
            size="sm"
            onClick={() => {
              saveMutation.mutate({
                key: "max_concurrent",
                value: String(maxConcurrent),
              });
              saveMutation.mutate({
                key: "session_timeout",
                value: String(sessionTimeout),
              });
            }}
            disabled={saveMutation.isPending}
          >
            Save Global Settings
          </Button>
        </CardContent>
      </Card>

      {/* Regenerate Token Dialog */}
      <Dialog open={regenOpen} onOpenChange={setRegenOpen}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Regenerate Worker Token</DialogTitle>
            <DialogDescription>
              This will disconnect the current worker and require updating the
              worker's .env file with the new token. Are you sure?
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRegenOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => {
                const newToken = crypto.randomUUID();
                saveMutation.mutate({ key: "worker_secret_token", value: newToken });
                setRegenOpen(false);
                toast.success("Token regenerated. Update your worker .env.");
              }}
            >
              Regenerate
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
