"use client";

import { AlertTriangle, type LucideIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import type { JobStatus } from "@/lib/api";
import { cn } from "@/lib/utils";

export function PageHeader({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-lg font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  children,
  className,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-2 px-6 py-12 text-center", className)}>
      <span className="flex size-9 items-center justify-center rounded-full bg-muted text-muted-foreground">
        <Icon className="size-4" />
      </span>
      <p className="text-sm font-medium">{title}</p>
      {description && <p className="max-w-sm text-sm text-muted-foreground">{description}</p>}
      {children && <div className="mt-2 flex flex-wrap justify-center gap-2">{children}</div>}
    </div>
  );
}

export function ErrorState({ message, className }: { message: string; className?: string }) {
  return (
    <div role="alert" className={cn("flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm", className)}>
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" />
      <span>{message}</span>
    </div>
  );
}

export function StatTile({
  label,
  value,
  hint,
  icon: Icon,
  loading,
}: {
  label: string;
  value: string;
  hint?: string;
  icon?: LucideIcon;
  loading?: boolean;
}) {
  return (
    <Card size="sm">
      <CardContent className="flex flex-col gap-1">
        <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
          <span className="truncate">{label}</span>
          {Icon && <Icon className="size-3.5 shrink-0" />}
        </div>
        {loading ? (
          <Skeleton className="h-7 w-16" />
        ) : (
          <div className="text-2xl font-semibold tabular-nums tracking-tight">{value}</div>
        )}
        {hint && <div className="truncate text-xs text-muted-foreground">{hint}</div>}
      </CardContent>
    </Card>
  );
}

const SCORE_STYLES = [
  { min: 90, className: "bg-primary text-primary-foreground" },
  { min: 70, className: "bg-primary/15 text-primary" },
  { min: 50, className: "bg-muted text-foreground" },
  { min: 0, className: "bg-muted text-muted-foreground" },
];

export function scoreLabel(score: number): string {
  if (score >= 90) return "Excellent match";
  if (score >= 70) return "Strong match";
  if (score >= 50) return "Moderate match";
  return "Low relevance";
}

export function ScoreBadge({ score, className }: { score: number; className?: string }) {
  const style = SCORE_STYLES.find((s) => score >= s.min) ?? SCORE_STYLES[3];
  return (
    <span
      title={scoreLabel(score)}
      className={cn("inline-flex h-5 min-w-8 items-center justify-center rounded px-1.5 text-xs font-semibold tabular-nums", style.className, className)}
    >
      {score}
    </span>
  );
}

const JOB_STATUS: Record<JobStatus, { label: string; className: string }> = {
  pending: { label: "Pending", className: "bg-muted text-muted-foreground" },
  running: { label: "Running", className: "bg-primary/15 text-primary" },
  paused: { label: "Paused", className: "bg-warning/15 text-warning" },
  stopped: { label: "Stopped", className: "bg-muted text-foreground" },
  completed: { label: "Completed", className: "bg-success/15 text-success" },
  failed: { label: "Failed", className: "bg-destructive/10 text-destructive" },
};

export function JobStatusBadge({ status }: { status: JobStatus }) {
  const style = JOB_STATUS[status] ?? JOB_STATUS.pending;
  return (
    <Badge variant="secondary" className={cn("gap-1.5 border-transparent", style.className)}>
      {status === "running" && <span className="size-1.5 animate-pulse rounded-full bg-current" />}
      {style.label}
    </Badge>
  );
}

export function TableSkeleton({ rows = 8, columns = 6 }: { rows?: number; columns?: number }) {
  return (
    <div className="divide-y">
      {Array.from({ length: rows }, (_, r) => (
        <div key={r} className="flex items-center gap-4 px-3 py-2.5">
          {Array.from({ length: columns }, (_, c) => (
            <Skeleton key={c} className={cn("h-4", c === 0 ? "w-40" : "flex-1")} />
          ))}
        </div>
      ))}
    </div>
  );
}
