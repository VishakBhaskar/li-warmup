import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { WorkerStatus } from "@/types";

function formatLabel(value: string) {
  return value
    .replaceAll("_", " ")
    .replace(/\b\w/g, (match) => match.toUpperCase());
}

export function RuntimeModeBadges({
  workerStatus,
  mode,
  mockMode,
  debugMode,
  artifactCaptureEnabled,
  environmentLabel,
  className,
}: {
  workerStatus?: WorkerStatus;
  mode?: string | null;
  mockMode?: boolean;
  debugMode?: boolean;
  artifactCaptureEnabled?: boolean;
  environmentLabel?: string | null;
  className?: string;
}) {
  const resolvedMode = mode ?? workerStatus?.mode ?? null;
  const resolvedMockMode = mockMode ?? workerStatus?.mock_mode ?? false;
  const resolvedDebugMode = debugMode ?? workerStatus?.debug_mode ?? false;
  const resolvedArtifactCaptureEnabled =
    artifactCaptureEnabled ?? workerStatus?.artifact_capture_enabled ?? false;
  const resolvedEnvironmentLabel =
    environmentLabel ?? workerStatus?.environment_label ?? null;
  const hasExplicitRuntimeData =
    mode !== undefined ||
    mockMode !== undefined ||
    debugMode !== undefined ||
    artifactCaptureEnabled !== undefined ||
    environmentLabel !== undefined;
  const badges: Array<{ key: string; label: string; variant: "secondary" | "outline" }> = [];

  if (resolvedMockMode) {
    badges.push({ key: "mock", label: "Mock Mode", variant: "secondary" });
  } else if (resolvedMode) {
    badges.push({
      key: "mode",
      label: `${formatLabel(resolvedMode)} Mode`,
      variant: "outline",
    });
  } else if (hasExplicitRuntimeData || workerStatus?.online) {
    badges.push({
      key: "mode",
      label: "Normal Mode",
      variant: "outline",
    });
  }

  if (resolvedDebugMode) {
    badges.push({ key: "debug", label: "Debug/Test", variant: "outline" });
  }

  if (resolvedArtifactCaptureEnabled) {
    badges.push({
      key: "artifacts",
      label: "Artifacts On",
      variant: "outline",
    });
  }

  if (resolvedEnvironmentLabel) {
    badges.push({
      key: "environment",
      label: formatLabel(resolvedEnvironmentLabel),
      variant: "outline",
    });
  }

  return (
    <div className={cn("flex flex-wrap gap-1.5", className)}>
      {badges.map((badge) => (
        <Badge key={badge.key} variant={badge.variant}>
          {badge.label}
        </Badge>
      ))}
    </div>
  );
}
