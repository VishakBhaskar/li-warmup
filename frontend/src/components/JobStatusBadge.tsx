import { Badge } from "@/components/ui/badge";
import { jobStatusVariant } from "@/lib/job-utils";

export function JobStatusBadge({ status }: { status: string }) {
  const label = status
    .replaceAll("_", " ")
    .replace(/\b\w/g, (match) => match.toUpperCase());

  return (
    <Badge variant={jobStatusVariant[status] ?? "outline"}>
      {label}
    </Badge>
  );
}
