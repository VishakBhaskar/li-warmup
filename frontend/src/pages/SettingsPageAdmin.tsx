import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Copy, Eye, EyeOff, RefreshCw, Send, Wifi, WifiOff } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  getRuntimeSettings,
  getSettings,
  getWorkerStatus,
  rotateWorkerToken,
  sendTestEmail,
  updateSetting,
} from "@/lib/api";
import { useWorkerStatus } from "@/hooks/useWorkerStatus";
import { RuntimeModeBadges } from "@/components/RuntimeModeBadges";

function SecretInput({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
}) {
  const [show, setShow] = useState(false);

  return (
    <div className="relative">
      <Input
        type={show ? "text" : "password"}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
      />
      <button
        type="button"
        className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
        onClick={() => setShow((current) => !current)}
      >
        {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
      </button>
    </div>
  );
}

function CopyField({ label, value }: { label: string; value: string }) {
  return (
    <div className="space-y-1.5">
      <label className="text-xs font-medium text-muted-foreground">{label}</label>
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

export default function SettingsPageAdmin() {
  const queryClient = useQueryClient();
  const workerStatus = useWorkerStatus();
  const [regenOpen, setRegenOpen] = useState(false);

  const [multiloginEmailDraft, setMultiloginEmail] = useState<string | null>(null);
  const [multiloginPassword, setMultiloginPassword] = useState("");
  const [alertEmailDraft, setAlertEmail] = useState<string | null>(null);
  const [resendApiKey, setResendApiKey] = useState("");
  const [sessionTimeoutMinutesDraft, setSessionTimeoutMinutes] = useState<number | null>(null);

  const { data: settings } = useQuery({
    queryKey: ["settings"],
    queryFn: getSettings,
  });

  const { data: runtime } = useQuery({
    queryKey: ["runtime-settings"],
    queryFn: getRuntimeSettings,
  });

  const { data: wsStatus } = useQuery({
    queryKey: ["worker-status"],
    queryFn: getWorkerStatus,
    refetchInterval: 30_000,
  });
  const lastHeartbeat = (wsStatus as { last_heartbeat?: string } | undefined)?.last_heartbeat;
  const multiloginEmail = multiloginEmailDraft ?? settings?.multilogin_email?.value ?? "";
  const alertEmail = alertEmailDraft ?? settings?.alert_email?.value ?? "";
  const sessionTimeoutMinutes = sessionTimeoutMinutesDraft ?? runtime?.session_timeout_minutes ?? 45;

  const saveSettingMutation = useMutation({
    mutationFn: ({ key, value }: { key: string; value: string }) => updateSetting(key, value),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["settings"] });
      queryClient.invalidateQueries({ queryKey: ["runtime-settings"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });

  const rotateTokenMutation = useMutation({
    mutationFn: rotateWorkerToken,
    onSuccess: () => {
      toast.success("Worker token rotated");
      queryClient.invalidateQueries({ queryKey: ["settings"] });
      queryClient.invalidateQueries({ queryKey: ["runtime-settings"] });
      setRegenOpen(false);
    },
    onError: (error: Error) => toast.error(error.message),
  });

  const testEmailMutation = useMutation({
    mutationFn: sendTestEmail,
    onSuccess: (data) => toast.success(data.message),
    onError: (error: Error) => toast.error(error.message),
  });

  async function saveValues(values: Array<{ key: string; value: string }>, successMessage: string) {
    for (const value of values) {
      await saveSettingMutation.mutateAsync(value);
    }
    toast.success(successMessage);
  }

  return (
    <div className="space-y-6 p-6">
      <h1 className="text-2xl font-bold">Settings</h1>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Worker Runtime</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex items-center gap-3">
            <span className="text-sm font-medium">Status:</span>
            {workerStatus.online ? (
              <Badge variant="default">
                <Wifi className="mr-1 size-3" /> Online
              </Badge>
            ) : (
              <Badge variant="destructive">
                <WifiOff className="mr-1 size-3" /> Offline
              </Badge>
            )}
            {lastHeartbeat && (
              <span className="text-xs text-muted-foreground">
                Last heartbeat:{" "}
                {new Date(lastHeartbeat).toLocaleTimeString()}
              </span>
            )}
          </div>
          <RuntimeModeBadges workerStatus={workerStatus} />

          <CopyField
            label="Worker WebSocket URL"
            value={runtime?.worker_ws_url ?? "Loading..."}
          />
          <CopyField
            label="Worker Secret Token"
            value={runtime?.worker_secret_token ?? "Loading..."}
          />

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Session Timeout (minutes)</label>
              <Input
                type="number"
                min={10}
                max={120}
                value={sessionTimeoutMinutes}
                onChange={(event) => setSessionTimeoutMinutes(Number(event.target.value))}
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Concurrency</label>
              <Input readOnly value={runtime?.max_concurrent ?? 1} />
              <p className="text-xs text-muted-foreground">
                Single-worker mode is enforced until safety caps are fully validated.
              </p>
            </div>
          </div>

          <div className="flex gap-2">
            <Button
              size="sm"
              onClick={() =>
                saveValues(
                  [{ key: "session_timeout", value: String(sessionTimeoutMinutes) }],
                  "Runtime settings saved",
                )
              }
              disabled={saveSettingMutation.isPending}
            >
              Save Runtime Settings
            </Button>
            <Button variant="outline" size="sm" onClick={() => setRegenOpen(true)}>
              <RefreshCw className="mr-1 size-4" />
              Rotate Worker Token
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Multilogin Configuration</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Multilogin Email</label>
              <Input
                value={multiloginEmail}
                onChange={(event) => setMultiloginEmail(event.target.value)}
                placeholder="name@example.com"
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Multilogin Password</label>
              <SecretInput
                value={multiloginPassword}
                onChange={setMultiloginPassword}
                placeholder={settings?.multilogin_password?.value ? "Stored and masked" : "Enter password"}
              />
            </div>
          </div>

          <Button
            size="sm"
            onClick={() =>
              saveValues(
                [
                  { key: "multilogin_email", value: multiloginEmail },
                  ...(multiloginPassword
                    ? [{ key: "multilogin_password", value: multiloginPassword }]
                    : []),
                ],
                "Multilogin settings saved",
              )
            }
            disabled={saveSettingMutation.isPending}
          >
            Save Multilogin Settings
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Email Notifications</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Alert Email Address</label>
              <Input
                value={alertEmail}
                onChange={(event) => setAlertEmail(event.target.value)}
                placeholder="alerts@example.com"
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-muted-foreground">Resend API Key</label>
              <SecretInput
                value={resendApiKey}
                onChange={setResendApiKey}
                placeholder={settings?.resend_api_key?.value ? "Stored and masked" : "re_xxxxx"}
              />
            </div>
          </div>

          <div className="flex gap-2">
            <Button
              size="sm"
              onClick={() =>
                saveValues(
                  [
                    { key: "alert_email", value: alertEmail },
                    ...(resendApiKey ? [{ key: "resend_api_key", value: resendApiKey }] : []),
                  ],
                  "Email settings saved",
                )
              }
              disabled={saveSettingMutation.isPending}
            >
              Save Email Settings
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => testEmailMutation.mutate()}
              disabled={testEmailMutation.isPending}
            >
              <Send className="mr-1 size-4" />
              Send Test Email
            </Button>
          </div>
        </CardContent>
      </Card>

      <Dialog open={regenOpen} onOpenChange={setRegenOpen}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Rotate Worker Token</DialogTitle>
            <DialogDescription>
              This updates the backend auth token immediately. Restart the worker with the new
              token before reconnecting it.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRegenOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => rotateTokenMutation.mutate()}
              disabled={rotateTokenMutation.isPending}
            >
              {rotateTokenMutation.isPending ? "Rotating..." : "Rotate Token"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
