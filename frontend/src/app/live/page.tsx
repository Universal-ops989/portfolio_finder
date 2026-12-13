"use client";

import { Activity, ExternalLink, FastForward, Loader2, Pause, Play, RefreshCw, Square, Wifi, WifiOff } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { EmptyState, ErrorState, JobStatusBadge, PageHeader, ScoreBadge, StatTile } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage, fetcher, type Job, type LogEntry, type SiteRow } from "@/lib/api";
import { formatDuration, formatNumber, formatTime, hostOf } from "@/lib/format";
import { useJobEvents } from "@/lib/use-job-events";
import { cn } from "@/lib/utils";

const LOG_STYLES: Record<LogEntry["level"], string> = {
  info: "text-muted-foreground",
  success: "text-success",
  warning: "text-warning",
  error: "text-destructive",
};

function useNow(active: boolean) {
  const [now, setNow] = useState(0);
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [active]);
  return now;
}

function ActivityLog({ logs }: { logs: LogEntry[] }) {
  const container = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  useEffect(() => {
    const element = container.current;
    if (element && pinned.current) element.scrollTop = element.scrollHeight;
  }, [logs]);
  return (
    <div
      ref={container}
      onScroll={(event) => {
        const el = event.currentTarget;
        pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
      }}
      className="h-80 overflow-auto rounded-md border bg-muted/30 p-2 font-mono text-xs leading-5"
      aria-live="polite"
    >
      {logs.length === 0 ? (
        <p className="p-2 text-muted-foreground">Waiting for activity…</p>
      ) : (
        logs.map((entry) => (
          <div key={entry.id} className="flex gap-2">
            <span className="shrink-0 text-muted-foreground/70">{formatTime(entry.ts)}</span>
            <span className={cn("min-w-0 break-words", LOG_STYLES[entry.level])}>{entry.message}</span>
          </div>
        ))
      )}
    </div>
  );
}

function LiveMonitor() {
  const router = useRouter();
  const params = useSearchParams();
  const { data: jobs, error: jobsError, isLoading, mutate: mutateJobs } = useSWR<{ items: Job[] }>("/api/jobs?limit=50", fetcher, {
    refreshInterval: 5000,
  });
  const requested = params.get("job") ? Number(params.get("job")) : null;
  const fallback = jobs?.items.find((j) => j.status === "running" || j.status === "paused") ?? jobs?.items[0];
  const jobId = requested ?? fallback?.id ?? null;
  const job = jobs?.items.find((j) => j.id === jobId);

  const live = useJobEvents(jobId);
  const progress = live.progress ?? job?.progress ?? null;
  const status = progress?.status ?? job?.status;
  const running = status === "running";
  const now = useNow(running);
  const elapsed = progress
    ? progress.elapsed_seconds + (running && now && live.receivedAt ? Math.max(0, (now - live.receivedAt) / 1000) : 0)
    : 0;

  const { data: failedSites, mutate: mutateFailed } = useSWR<{ total: number; items: SiteRow[] }>(
    jobId !== null && progress && progress.failed + progress.skipped > 0 ? `/api/jobs/${jobId}/sites?status=failed,skipped&limit=50` : null,
    fetcher,
    { refreshInterval: running ? 5000 : 0 },
  );
  const [busy, setBusy] = useState<string | null>(null);

  const act = async (action: "pause" | "resume" | "stop" | "retry-failed", success: string) => {
    if (jobId === null) return;
    setBusy(action);
    try {
      await api(`/api/jobs/${jobId}/${action}`, { method: "POST" });
      toast.success(success);
      void mutateJobs();
      void mutateFailed();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const continueSearch = async () => {
    if (jobId === null) return;
    setBusy("continue");
    try {
      const created = await api<Job>(`/api/jobs/${jobId}/continue`, { method: "POST" });
      toast.success("Search continued", { description: "Searching for more websites with the same conditions." });
      void mutateJobs();
      router.replace(`/live?job=${created.id}`);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  if (jobsError) return <ErrorState message={errorMessage(jobsError)} />;
  if (isLoading) return <Skeleton className="h-96 w-full" />;
  if (!jobs?.items.length || jobId === null) {
    return (
      <Card>
        <EmptyState icon={Activity} title="No jobs yet" description="Start a search or import URLs to watch scraping progress here in real time.">
          <Button nativeButton={false} render={<Link href="/search" />}>New search</Button>
          <Button variant="outline" nativeButton={false} render={<Link href="/import" />}>Import files</Button>
        </EmptyState>
      </Card>
    );
  }

  const jobItems = jobs.items.map((j) => ({ value: String(j.id), label: `#${j.id} · ${j.name}` }));
  const canResume = status === "paused" || status === "stopped" || status === "failed" || status === "pending";
  const current = progress?.current_sites ?? [];

  return (
    <div className="flex flex-col gap-4">
      <Card size="sm">
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <Select items={jobItems} value={String(jobId)} onValueChange={(value) => router.replace(`/live?job=${value}`)}>
              <SelectTrigger className="w-full sm:w-80" aria-label="Job">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {jobItems.map((item) => (
                  <SelectItem key={item.value} value={item.value}>
                    {item.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {status && <JobStatusBadge status={status} />}
            <span className="flex items-center gap-1 text-xs text-muted-foreground" title={live.connected ? "Receiving live updates" : "Reconnecting to the live stream"}>
              {live.connected ? <Wifi className="size-3.5" /> : <WifiOff className="size-3.5" />}
              {live.connected ? "Live" : "Offline"}
            </span>
            <div className="ml-auto flex flex-wrap gap-2">
              {running && (
                <Button variant="outline" disabled={busy !== null} onClick={() => act("pause", "Job paused")}>
                  {busy === "pause" ? <Loader2 className="size-3.5 animate-spin" /> : <Pause className="size-3.5" />}
                  Pause
                </Button>
              )}
              {canResume && (
                <Button disabled={busy !== null} onClick={() => act("resume", status === "pending" ? "Job started" : "Job resumed")}>
                  {busy === "resume" ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />}
                  {status === "pending" ? "Start" : "Resume"}
                </Button>
              )}
              {(running || status === "paused") && (
                <Button variant="destructive" disabled={busy !== null} onClick={() => act("stop", "Job stopped")}>
                  {busy === "stop" ? <Loader2 className="size-3.5 animate-spin" /> : <Square className="size-3.5" />}
                  Stop
                </Button>
              )}
              {(progress?.failed ?? 0) > 0 && (
                <Button variant="outline" disabled={busy !== null} onClick={() => act("retry-failed", "Retrying failed websites")}>
                  {busy === "retry-failed" ? <Loader2 className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />}
                  Retry failed ({progress?.failed})
                </Button>
              )}
            </div>
          </div>

          <div>
            <div className="mb-1.5 flex items-baseline justify-between gap-3 text-sm">
              <span className="min-w-0 truncate text-muted-foreground">
                {progress?.phase === "discovering" && (
                  <>
                    Searching{" "}
                    {progress.current_query ? <span className="font-mono text-xs text-foreground">{progress.current_query}</span> : "…"}{" "}
                    <span className="text-xs">
                      (query {Math.min(progress.query_index + 1, progress.queries_total)} of {progress.queries_total})
                    </span>
                  </>
                )}
                {progress?.phase === "scraping" && (status === "running" ? "Scraping discovered websites" : "Scraping is not running")}
                {progress?.phase === "done" && (status === "completed" ? "Finished" : status === "failed" ? "Failed" : "Stopped before finishing")}
              </span>
              <span className="shrink-0 font-semibold tabular-nums">{(progress?.percent ?? 0).toFixed(0)}%</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress?.percent ?? 0)}>
              <div className={cn("h-full rounded-full bg-primary transition-[width] duration-500", status === "paused" && "opacity-50")} style={{ width: `${progress?.percent ?? 0}%` }} />
            </div>
            {progress?.error && <ErrorState message={progress.error} className="mt-3" />}
          </div>

          <div className="min-h-5 text-xs text-muted-foreground">
            {current.length > 0 ? (
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <Loader2 className="size-3 animate-spin" />
                Processing:
                {current.slice(0, 5).map((url) => (
                  <span key={url} className="font-mono text-foreground">
                    {hostOf(url)}
                  </span>
                ))}
                {current.length > 5 && <span>+{current.length - 5} more</span>}
              </span>
            ) : (
              running && "Waiting for the next website…"
            )}
          </div>
        </CardContent>
      </Card>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
        <StatTile label="Discovered" value={formatNumber(progress?.discovered)} />
        <StatTile label="Processed" value={formatNumber(progress?.succeeded)} hint="scraped successfully" />
        <StatTile label="Valid portfolios" value={formatNumber(progress?.valid)} />
        <StatTile label="Failed" value={formatNumber(progress ? progress.failed + progress.skipped : undefined)} hint={progress?.skipped ? `${progress.skipped} access-restricted` : undefined} />
        <StatTile label="Remaining" value={formatNumber(progress?.remaining)} />
        <StatTile label="Duplicates" value={formatNumber(progress?.duplicates)} hint={progress?.filtered ? `${progress.filtered} filtered out` : undefined} />
        <StatTile label="Execution time" value={formatDuration(elapsed)} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card size="sm">
          <CardHeader>
            <CardTitle>Activity log</CardTitle>
            <CardDescription>Newest entries at the bottom</CardDescription>
          </CardHeader>
          <CardContent>
            <ActivityLog logs={live.logs} />
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardTitle>Latest results</CardTitle>
            <CardDescription>Websites processed while this page is open</CardDescription>
          </CardHeader>
          <CardContent className="px-0">
            {live.sites.length === 0 ? (
              <p className="px-3 py-8 text-center text-sm text-muted-foreground">
                {running ? "Results will appear here as websites are processed." : "Open this page while a job runs to see results arrive."}
              </p>
            ) : (
              <ul className="h-80 divide-y overflow-auto border-t">
                {live.sites.map((site) => (
                  <li key={site.id} className="flex items-center gap-3 px-3 py-1.5 text-sm">
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-medium">{site.portfolio?.name ?? hostOf(site.url)}</div>
                      <div className="truncate text-xs text-muted-foreground">
                        {site.portfolio ? [site.portfolio.title, hostOf(site.url)].filter(Boolean).join(" · ") : site.error}
                      </div>
                    </div>
                    {site.portfolio ? (
                      <>
                        {!site.portfolio.is_portfolio && <span className="text-xs text-muted-foreground">not a match</span>}
                        <ScoreBadge score={site.portfolio.score} />
                      </>
                    ) : (
                      <span className={cn("text-xs", site.status === "skipped" ? "text-warning" : "text-destructive")}>
                        {site.status === "skipped" ? "Skipped" : "Failed"}
                      </span>
                    )}
                    <a href={site.url} target="_blank" rel="noopener noreferrer" aria-label={`Open ${site.url}`} className="text-muted-foreground hover:text-foreground">
                      <ExternalLink className="size-3.5" />
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      {failedSites && failedSites.items.length > 0 && (
        <Card size="sm">
          <CardHeader>
            <CardTitle>Failed and skipped websites</CardTitle>
            <CardDescription>
              Failed sites can be retried. Sites skipped for robots.txt, logins or bot protection are never retried automatically.
            </CardDescription>
          </CardHeader>
          <CardContent className="px-0">
            <ul className="max-h-64 divide-y overflow-auto border-t text-sm">
              {failedSites.items.map((site) => (
                <li key={site.id} className="flex items-center gap-3 px-3 py-1.5">
                  <span className="min-w-0 flex-1 truncate font-mono text-xs">{site.url}</span>
                  <span className="min-w-0 max-w-[50%] truncate text-xs text-muted-foreground">{site.error}</span>
                  <span className={cn("w-14 text-right text-xs", site.status === "skipped" ? "text-warning" : "text-destructive")}>
                    {site.status === "skipped" ? "Skipped" : "Failed"}
                  </span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {status === "completed" && (
        <div className="flex flex-wrap items-center justify-end gap-2">
          {job?.can_continue && (
            <>
              <span className="mr-auto text-sm text-muted-foreground">
                {job.progress.query_index < job.progress.queries_total
                  ? `This search stopped at its maximum of ${job.criteria.max_results?.toLocaleString()} websites. More result pages are still unread.`
                  : "Every query of this search has been read. Continue search runs new variations of the same conditions (cities in the state, more phrasings and hosting sites) and skips websites already found."}
              </span>
              <Button variant="outline" disabled={busy !== null} onClick={continueSearch}>
                {busy === "continue" ? <Loader2 className="size-3.5 animate-spin" /> : <FastForward className="size-3.5" />}
                Continue search
              </Button>
            </>
          )}
          <Button nativeButton={false} render={<Link href={`/portfolios?job=${jobId}`} />}>View this job&apos;s portfolios</Button>
        </div>
      )}
    </div>
  );
}

export default function LivePage() {
  return (
    <>
      <PageHeader title="Live Scraping" description="Real-time progress of searches and imports." />
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <LiveMonitor />
      </Suspense>
    </>
  );
}
